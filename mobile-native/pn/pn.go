// Package pn is the app's private-network node (b94, stage 1): a userspace node (tsnet, no VpnService, nothing
// changed for other apps) and a proxy on 127.0.0.1 through which the app's own HTTPS reaches exactly one place on the
// private network. TLS stays inside the tunnel: the app's certificate checks are unchanged.
//
// Vetting (8 and 22 Dec 2026): tailscale.com v1.106.4, Go 1.27.5 or newer, golang.org/x/net 0.64.0 or newer, the tags of
// tags.txt (ts_omit_logtail and ts_omit_netlog among them: no log upload), ControlURL always set, the vendor's
// control server refused by TS_PANIC_IF_HIT_MAIN_CONTROL, no log written to stderr. tags.txt is the output of
// `go run ./cmd/featuretags --min --tsnet --add=nattraversal,dns` at v1.106.4 minus ts_omit_ipnbus: tsnet's Up
// watches the IPN bus and answers 404 without it (found on the test control server, 11 Dec 2026).
package pn

import (
	"bufio"
	"context"
	"crypto/rand"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"sync"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/ipn"
	"tailscale.com/net/dnsfallback/fallbacknames"
	"tailscale.com/tsnet"
)

// Store keeps the node's state (its private key among it). The app seals every value with its Keystore data key and
// keeps it in the no-backup safe; an empty value means "nothing kept".
type Store interface {
	Read(key string) ([]byte, error)
	Write(key string, value []byte) error
}

// Config is what the app gives one start.
type Config struct {
	Dir        string // the node's own folder in noBackupFilesDir; emptied by every wipe
	ControlURL string // the private network's control server; never empty
	AuthKey    string // the one-time join key; used only when Store holds no state
	Hostname   string // a neutral name, never a person's
	Host       string // what the app connects to, "name:443": the only CONNECT target allowed
	Target     string // the server's private address, "100.x.y.z:443": where that name is sent
	UpSeconds  int    // how long joining may take
}

// Node is one running node and its proxy.
type Node struct {
	Port   int    // the proxy's port on 127.0.0.1
	Secret string // the proxy's password, new at every start, in memory only

	srv  *tsnet.Server
	ln   net.Listener
	dial func(ctx context.Context, network, address string) (net.Conn, error)
	once sync.Once
}

const user = "pn"

// The proxy's time limits: a request's header must arrive within headerWait, a kept-open connection without a request
// closes after idleWait, a tunnel to the private network must open within dialWait. Variables only for the test.
var headerWait, idleWait, dialWait = 10 * time.Second, 60 * time.Second, 15 * time.Second

type sealed struct{ s Store }

func (k sealed) ReadState(id ipn.StateKey) ([]byte, error) {
	b, err := k.s.Read(string(id))
	if err != nil {
		return nil, err
	}
	if len(b) == 0 {
		return nil, ipn.ErrStateNotExist
	}
	return b, nil
}

func (k sealed) WriteState(id ipn.StateKey, bs []byte) error { return k.s.Write(string(id), bs) }

func quiet(string, ...any) {}

// Start joins (or rejoins with the kept state) and opens the proxy. On any failure nothing keeps running.
func Start(c *Config, s Store) (*Node, error) {
	if c == nil || s == nil || c.ControlURL == "" || c.Dir == "" || c.Hostname == "" || c.Host == "" || c.Target == "" {
		return nil, errors.New("pn: incomplete config")
	}
	u, err := url.Parse(c.ControlURL)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" {
		return nil, errors.New("pn: the control server is reached encrypted only")
	}
	// Tailscale's own fallback DNS (bootstrap DNS through its relays, net/dnsfallback) answers only for its own names
	// (fallbacknames.IsTailscaleHost); with a control server of ours it is never asked. Refusing those names keeps it so.
	if fallbacknames.IsTailscaleHost(u.Hostname()) {
		return nil, errors.New("pn: not our control server")
	}
	envknob.Setenv("TS_PANIC_IF_HIT_MAIN_CONTROL", "1")
	envknob.SetNoLogsNoSupport() // a second guard; the tag ts_omit_logtail is the switch
	srv := &tsnet.Server{
		Dir: c.Dir, Store: sealed{s}, Hostname: c.Hostname, ControlURL: c.ControlURL, AuthKey: c.AuthKey,
		UserLogf: quiet, Logf: quiet,
	}
	// Not Ephemeral here: tsnet logs an ephemeral node out at every Close, so a lock would cost a new key. The join key
	// is ephemeral on the server instead (pn_join), so the control server removes a node idle past its limit (30 min).
	wait := time.Duration(c.UpSeconds) * time.Second
	if wait <= 0 {
		wait = 30 * time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), wait)
	defer cancel()
	if _, err := srv.Up(ctx); err != nil {
		srv.Close()
		return nil, err
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		srv.Close()
		return nil, err
	}
	raw := make([]byte, 32)
	if _, err := rand.Read(raw); err != nil {
		ln.Close()
		srv.Close()
		return nil, err
	}
	n := &Node{Port: ln.Addr().(*net.TCPAddr).Port, Secret: hex.EncodeToString(raw), srv: srv, ln: ln, dial: srv.Dial}
	go n.serve(c.Host, c.Target)
	return n, nil
}

// serve answers each connection on its own. Not net/http's server: that closes a connection after every refused CONNECT
// ("Connection: close"), while Android's own HTTP code sends the password on the connection that asked for it.
func (n *Node) serve(host, target string) {
	for {
		c, err := n.ln.Accept()
		if errors.Is(err, net.ErrClosed) {
			return
		}
		if err != nil { // for example too many open files: the proxy goes on
			time.Sleep(100 * time.Millisecond)
			continue
		}
		go n.answer(c, host, target)
	}
}

const (
	maxAsks  = 4         // requests on one connection: Android needs two (without the password, with it)
	maxBytes = 16 * 1024 // of all their headers
)

// answer: CONNECT only, to Host only, with the password only; the tunnel goes to Target on the private network. A slow or
// idle client cannot hold the proxy (a tunnel, once open, has no time limit of its own).
func (n *Node) answer(c net.Conn, host, target string) {
	defer c.Close()
	want := []byte("Basic " + base64.StdEncoding.EncodeToString([]byte(user+":"+n.Secret)))
	r := bufio.NewReader(io.LimitReader(c, maxBytes))
	c.SetDeadline(time.Now().Add(headerWait))
	for range maxAsks {
		q, err := http.ReadRequest(r)
		if err != nil {
			return
		}
		if subtle.ConstantTimeCompare([]byte(q.Header.Get("Proxy-Authorization")), want) != 1 {
			if refuse(c, http.StatusProxyAuthRequired, "Proxy-Authenticate: Basic realm=\"pn\"\r\n") != nil {
				return
			}
			c.SetDeadline(time.Now().Add(idleWait)) // the same connection asks again, now with the password
			continue
		}
		if q.Method != http.MethodConnect {
			refuse(c, http.StatusMethodNotAllowed, "Connection: close\r\n")
			return
		}
		if q.Host != host {
			refuse(c, http.StatusForbidden, "Connection: close\r\n")
			return
		}
		n.tunnel(c, r, target)
		return
	}
}

func refuse(c net.Conn, status int, header string) error {
	_, err := fmt.Fprintf(c, "HTTP/1.1 %d %s\r\n%sContent-Length: 0\r\n\r\n", status, http.StatusText(status), header)
	return err
}

func (n *Node) tunnel(c net.Conn, r *bufio.Reader, target string) {
	c.SetDeadline(time.Time{}) // the header's time limit does not apply to the tunnel
	ctx, cancel := context.WithTimeout(context.Background(), dialWait)
	up, err := n.dial(ctx, "tcp", target)
	cancel()
	if err != nil {
		refuse(c, http.StatusBadGateway, "Connection: close\r\n")
		return
	}
	defer up.Close()
	if _, err := io.WriteString(c, "HTTP/1.1 200 Connection established\r\n\r\n"); err != nil {
		return
	}
	go func() {
		if b, _ := r.Peek(r.Buffered()); len(b) > 0 { // bytes the app sent right after the CONNECT
			up.Write(b)
		}
		io.Copy(up, c) // past r and its limit: r read ahead no more than what Peek gave
		up.Close()
	}()
	io.Copy(c, up)
}

// Close stops the proxy and the node; the kept state stays (the next unlock rejoins with it).
func (n *Node) Close() error {
	n.once.Do(func() {
		n.ln.Close()
		if n.srv != nil {
			n.srv.Close()
		}
	})
	return nil
}

// Leave tells the control server to remove this node, then closes. Best effort: the app wipes the state either way,
// and the control server removes an idle ephemeral node by itself.
func (n *Node) Leave() error {
	var err error
	if lc, e := n.srv.LocalClient(); e == nil {
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		err = lc.Logout(ctx)
		cancel()
	} else {
		err = e
	}
	n.Close()
	return err
}

// Address is the node's own private address (for the app's "This phone" line), empty when unknown.
func (n *Node) Address() string {
	ip4, _ := n.srv.TailscaleIPs()
	if !ip4.IsValid() {
		return ""
	}
	return ip4.String()
}

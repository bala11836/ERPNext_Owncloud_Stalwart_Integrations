package pn

// Runs without a control server: the proxy's rules against a pretend private network (net.Pipe).

import (
	"context"
	"io"
	"net"
	"strings"
	"testing"
	"time"
)

func pretendNode(t *testing.T, dialed *[]string) *Node {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	n := &Node{Port: ln.Addr().(*net.TCPAddr).Port, Secret: "made-up-secret", ln: ln}
	n.dial = func(_ context.Context, network, address string) (net.Conn, error) {
		*dialed = append(*dialed, network+" "+address)
		mine, theirs := net.Pipe()
		go func() {
			buf := make([]byte, 512)
			theirs.Read(buf)
			io.WriteString(theirs, "HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\npn-ok")
			theirs.Close()
		}()
		return mine, nil
	}
	go n.serve("erp.example.test:443", "100.100.0.5:443")
	t.Cleanup(func() { n.Close() })
	return n
}

func TestProxyRules(t *testing.T) {
	var dialed []string
	n := pretendNode(t, &dialed)
	cases := []struct {
		target, auth, method string
		want                 int
	}{
		{"erp.example.test:443", "", "CONNECT", 407},
		{"erp.example.test:443", user + ":wrong", "CONNECT", 407},
		{"erp.example.test:443", "other:" + n.Secret, "CONNECT", 407},
		{"other.example.test:443", user + ":" + n.Secret, "CONNECT", 403},
		{"erp.example.test:80", user + ":" + n.Secret, "CONNECT", 403},
		{"http://erp.example.test/", user + ":" + n.Secret, "GET", 405},
	}
	for _, c := range cases {
		code, conn := connect(t, n, c.target, c.auth, c.method)
		conn.Close()
		if code != c.want {
			t.Errorf("%s %s with %q: %d, want %d", c.method, c.target, c.auth, code, c.want)
		}
	}
	if len(dialed) != 0 {
		t.Fatal("a refused request reached the private network:", dialed)
	}
	code, conn := connect(t, n, "erp.example.test:443", user+":"+n.Secret, "CONNECT")
	if code != 200 {
		t.Fatal("the one name:", code)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(5 * time.Second))
	io.WriteString(conn, "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n")
	body, _ := io.ReadAll(conn)
	if !strings.HasSuffix(string(body), "pn-ok") {
		t.Fatalf("through the tunnel: %q", body)
	}
	if len(dialed) != 1 || dialed[0] != "tcp 100.100.0.5:443" {
		t.Fatal("dialed:", dialed)
	}
}

func TestStartRefusesBeforeAnythingRuns(t *testing.T) {
	store := &memStore{m: map[string][]byte{}}
	for _, control := range []string{"", "http://127.0.0.1:18080", "http://control.example.test", "https://", "https://controlplane.tailscale.com", "https://login.tailscale.com", "https://x.tailscale.io"} {
		// Refused by the config check itself ("pn: ..."), before tsnet starts or anything is dialed.
		if _, err := Start(&Config{Dir: t.TempDir(), ControlURL: control, Host: "a:443", Target: "b:443"}, store); err == nil || !strings.HasPrefix(err.Error(), "pn: ") {
			t.Errorf("not refused by the check: %q (%v)", control, err)
		}
	}
	if len(store.m) != 0 {
		t.Fatal("something was written")
	}
}

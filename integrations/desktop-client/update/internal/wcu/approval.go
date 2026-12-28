package wcu

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base32"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"io"
	"math/big"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

// What an administrator's phone signed, read here again. The phone app signs every settings change with the key in its
// secure chip: "unformat-decision-v1\n" and a small document with the person, the call and the SHA-256 of the exact
// request. The request's "value" is the very text the phone showed. So the PC works that text out of the list by itself
// and takes nothing else: whoever stands between the phone and the PC, our own ERP too, cannot give it another list.
// The ERP makes the same texts: erpnext_drive_integrations/desktop_updates/rules.py. Change both or neither; the file
// testdata/approvals.json is checked by both sides' tests.

const (
	decisionHead = "unformat-decision-v1\n"
	approvalCall = "erpnext_drive_integrations.custom_hr.api.admin_setting_set"
	approvalPage = "desktop_updates"
	keyRelease   = "release"
	keyPhones    = "phones"
	keyRecovery  = "recovery"      // the owner's new phone, put in by the other two
	keyStop      = "recovery_stop" // one of the three on the list before stops that

	recoveryWait = 24 * time.Hour // so long the owner's new phone waits: after the later signature, and on each PC after it was first read
	approvalDays = 60             // an approval counts for so long, whatever the list says
	offsetMax    = 24 * time.Hour // how far the phone's own clock may be from the server's
	serialAhead  = 24 * time.Hour // a serial is the clock's seconds: one from far ahead would block every later list
	bodyMax      = 32 << 10
	signedMax    = 8 << 10
	chainMax     = 500
)

// Approval is what the phone sent, byte for byte.
type Approval struct {
	Body      string `json:"body"`      // base64 of the exact request body
	Signed    string `json:"signed"`    // the signed document as in the header X-Signed-Decision, base64url
	Signature string `json:"signature"` // base64url; DER as Android gives it, or r and s side by side
}

// Phones says whose approval counts, and for what. The first list lies in config.json; every later one is approved by the
// owner's phone of the one before it, which it names in Prev. The one exception is Trust.Recovery.
type Phones struct {
	V       int    `json:"v"`
	Product string `json:"product"`
	Channel string `json:"channel"`
	Serial  int64  `json:"serial"`
	Prev    string `json:"prev,omitempty"` // SHA-256 of the list before it
	// Each is the base64 of a public key (SubjectPublicKeyInfo), and none stands in two places.
	Owner  string `json:"owner"`            // signs updates, and every change of this list
	Admin  string `json:"admin,omitempty"`  // signs updates
	Helper string `json:"helper,omitempty"` // signs no update; puts in the owner's new phone together with Admin
}

// Release is what a finished build hands to the ERP; the ERP makes the lists from it.
type Release struct {
	V       int     `json:"v"`
	Product string  `json:"product"`
	Channel string  `json:"channel"`
	Version string  `json:"version"`
	Engine  string  `json:"engine"`
	Phones  string  `json:"phones"` // SHA-256 of the trusted_phones inside: must be a list the ERP knows
	Package Package `json:"package"`
}

// Link is one step of the chain.
type Link struct {
	List     string    `json:"list"` // base64 of the exact bytes
	Approval Approval  `json:"approval"`
	Second   *Approval `json:"second,omitempty"` // only of the owner's new phone: Approval is the administrator's, this the helper's
	Stop     *Approval `json:"stop,omitempty"`   // of any one of the three phones on the list before it
}

// Trust is what a PC knows about the phones: the list that counts, and beside it the owner's new phone while its hours run. A stop from
// that time takes it back. When both waits are over and the file read then has no stop, it becomes the list that counts, for good:
// no stop counts after that, whatever time it names.
type Trust struct {
	Phones   Phones    `json:"phones"`
	Since    time.Time `json:"since,omitzero"` // from when the owner of Phones counts, if that phone came in as Recovery; none in an older file
	Recovery *Link     `json:"recovery,omitempty"`
	Wait     Wait      `json:"wait"` // of Recovery
}

// Wait is what this PC itself knows about the 24 hours. The phones' own times are not enough: two clocks set back, or a server in
// wrong hands, would skip them.
type Wait struct {
	Read   time.Time     `json:"read"`   // when this PC first read the replacement, by its clock
	Waited time.Duration `json:"waited"` // how long ago that is, as far as this PC can prove it
	Seen   time.Time     `json:"seen"`   // the latest time its clock has shown at a check; it never goes back
	Boot   time.Duration `json:"boot"`   // since Windows' start, at the last check
}

// passed adds what went by since the last check. boot counts on by itself and in sleep, so a clock that is set in between shortens
// nothing. Only over a new start of Windows the clock decides, and never by less than Windows runs since.
func (t Trust) passed(now time.Time, boot time.Duration) Trust {
	if t.Recovery == nil || t.Recovery.Stop != nil || t.Wait.Waited >= recoveryWait {
		return t
	}
	gone := boot - t.Wait.Boot
	if gone < 0 {
		gone = max(boot, now.Sub(t.Wait.Seen))
	}
	t.Wait.Waited += gone
	t.Wait.Boot = boot
	if now.After(t.Wait.Seen) {
		t.Wait.Seen = now
	}
	return t
}

// notHere: the chain goes on after the owner's new phone, which does not count on this PC yet. What comes before it holds.
const notHere = Error("phones_wait")

// envelope is the second line of an update list.
type envelope struct {
	Chain    []Link   `json:"chain"`
	Approval Approval `json:"approval"`
}

// written gives the one form in which a list counts: no spaces, the fields in our order. Whatever reads differently in
// another program (a field twice, a second spelling, bytes behind the end) is not this form.
func written(v any) []byte {
	data, _ := json.Marshal(v)
	return data
}

func readExact(data []byte, v any) bool {
	return json.Unmarshal(data, v) == nil && bytes.Equal(written(v), data)
}

// decode reads base64 in its one spelling; Go's own reader would skip line breaks.
func decode(e *base64.Encoding, s string) ([]byte, error) {
	if strings.ContainsAny(s, "\r\n") {
		return nil, Error("list_damaged")
	}
	return e.Strict().DecodeString(s)
}

func hexSum(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

var codeLetters = base32.NewEncoding("0123456789ABCDEFGHJKMNPQRSTVWXYZ").WithPadding(base32.NoPadding)

// ShortCode is the first 80 bits of a SHA-256 as a person compares them: 7F3K-92QM-4T6P-XW2H. No I, L, O or U.
func ShortCode(sum string) string {
	raw, err := hex.DecodeString(sum)
	if err != nil || len(raw) != sha256.Size {
		return ""
	}
	s := codeLetters.EncodeToString(raw[:10])
	return s[:4] + "-" + s[4:8] + "-" + s[8:12] + "-" + s[12:]
}

// Shown is the text the phone shows, and signs, for an update list. All that the list can do to a PC is in it.
func (l List) Shown() string {
	pause := "none"
	switch {
	case l.Paused && l.PausedBelow != "":
		pause = "every version, and later still every version older than " + l.PausedBelow
	case l.Paused:
		pause = "every version"
	case l.PausedBelow != "":
		pause = "every version older than " + l.PausedBelow
	}
	lines := []string{l.Product + " " + l.Version, "Code " + ShortCode(l.Package.SHA256), "Channel " + l.Channel, "Pause: " + pause}
	if l.TooOldAfter != "" {
		lines = append(lines, "Older versions stop after "+l.TooOldAfter)
	}
	return strings.Join(append(lines, "List "+hexSum(written(l))), "\n")
}

// Shown is the same for a list of phones; shownRecovery and shownStop are what is signed for the owner's new phone.
func (p Phones) Shown() string { return p.shown("Phones that approve updates of " + p.Product) }

func (p Phones) shownRecovery() string {
	return p.shown("New phone of the owner, counts after 24 hours")
}

func (p Phones) shownStop() string { return p.shown("Stop the owner's new phone") }

func (p Phones) shown(first string) string {
	return strings.Join(append(append([]string{first, "Channel " + p.Channel}, p.Codes()...), "List "+p.Sum()), "\n")
}

// Codes are the phones' short codes with what each may do, as the phone and the build show them.
func (p Phones) Codes() []string {
	var codes []string
	for _, each := range [][2]string{{"Owner", p.Owner}, {"Administrator", p.Admin}, {"Second administrator, signs no updates", p.Helper}} {
		if each[1] != "" {
			raw, _ := base64.StdEncoding.DecodeString(each[1])
			codes = append(codes, each[0]+" "+ShortCode(hexSum(raw)))
		}
	}
	return codes
}

// signers are the phones that approve updates, either one alone.
func (p Phones) signers() []string { return []string{p.Owner, p.Admin} }

func (p Phones) Sum() string { return hexSum(written(p)) }

// valid: for this product and channel, with an owner, only real P-256 keys, and none in two places.
func (p Phones) valid(c Config) bool {
	if p.V != 2 || p.Product != c.Product || p.Channel != c.Channel || p.Serial <= 0 || p.Owner == "" ||
		p.Owner == p.Admin || p.Owner == p.Helper || (p.Admin != "" && p.Admin == p.Helper) {
		return false
	}
	for _, k := range []string{p.Owner, p.Admin, p.Helper} {
		if k != "" && phoneKey(k) == nil {
			return false
		}
	}
	return true
}

func phoneKey(text string) *ecdsa.PublicKey {
	raw, err := decode(base64.StdEncoding, text)
	if err != nil {
		return nil
	}
	any, err := x509.ParsePKIXPublicKey(raw)
	key, ok := any.(*ecdsa.PublicKey)
	if err != nil || !ok || key.Curve != elliptic.P256() {
		return nil
	}
	if same, err := x509.MarshalPKIXPublicKey(key); err != nil || !bytes.Equal(same, raw) { // one key, one spelling
		return nil
	}
	return key
}

func signedBy(key *ecdsa.PublicKey, message, sig []byte) bool {
	sum := sha256.Sum256(message)
	if len(sig) == 64 && ecdsa.Verify(key, sum[:], new(big.Int).SetBytes(sig[:32]), new(big.Int).SetBytes(sig[32:])) {
		return true
	}
	return ecdsa.VerifyASN1(key, sum[:], sig)
}

// flat reads one JSON object without anything inside its values, and refuses what two programs could read in two ways:
// a name twice, bytes behind the end, broken letters.
func flat(data []byte) (map[string]any, bool) {
	if !utf8.Valid(data) {
		return nil, false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	if t, err := d.Token(); err != nil || t != json.Delim('{') {
		return nil, false
	}
	out := map[string]any{}
	for d.More() {
		name, err := d.Token()
		n, ok := name.(string)
		if _, twice := out[n]; err != nil || !ok || twice {
			return nil, false
		}
		value, err := d.Token()
		if _, inside := value.(json.Delim); err != nil || inside {
			return nil, false
		}
		out[n] = value
	}
	if t, err := d.Token(); err != nil || t != json.Delim('}') || d.InputOffset() != int64(len(data)) {
		return nil, false
	}
	if _, err := d.Token(); err != io.EOF {
		return nil, false
	}
	return out, true
}

func text(m map[string]any, name string) string { s, _ := m[name].(string); return s }

var markRE = regexp.MustCompile(`^[0-9a-f]{64}$`)

// signedAt is when a phone signed. early and late are its own clock and the same corrected by what it was told of the ERP's, in
// their order: whoever answers the phone can lie about the difference, so a rule that waits takes the late one.
type signedAt struct{ at, early, late time.Time }

// check tells whether one of these phones approved exactly this text, and when, by the phone's clock corrected as the
// ERP does it. The signature comes first: nothing of the rest is read before it holds.
func (a Approval) check(phones []string, key, shown string) (signedAt, error) {
	bad := Error("approval_damaged")
	var none signedAt
	body, err1 := decode(base64.StdEncoding, a.Body)
	document, err2 := decode(base64.RawURLEncoding, a.Signed)
	sig, err3 := decode(base64.RawURLEncoding, a.Signature)
	if err1 != nil || err2 != nil || err3 != nil || len(body) == 0 || len(body) > bodyMax || len(document) > signedMax {
		return none, bad
	}
	message := append([]byte(decisionHead), document...)
	by := ""
	for _, k := range phones {
		if pub := phoneKey(k); pub != nil && signedBy(pub, message, sig) {
			by = k
		}
	}
	if by == "" {
		return none, Error("approval_unknown")
	}
	doc, ok := flat(document)
	if !ok {
		return none, bad
	}
	if text(doc, "method") != approvalCall || text(doc, "user") == "" || text(doc, "body_sha256") != hexSum(body) {
		return none, Error("approval_other")
	}
	// The app writes the person's sign-in name there, or, because this file is public, the mark of its own key.
	if raw, _ := base64.StdEncoding.DecodeString(by); markRE.MatchString(text(doc, "user")) && text(doc, "user") != hexSum(raw) {
		return none, Error("approval_other")
	}
	sent, ok := flat(body)
	if !ok {
		return none, bad
	}
	// computer_request: only then the phone showed our text on the page for a change started on a computer.
	if text(sent, "page") != approvalPage || text(sent, "key") != key || text(sent, "value") != shown ||
		text(sent, "computer_request") == "" || text(sent, "request_id") == "" || text(sent, "request_id") != text(doc, "request_id") {
		return none, Error("approval_other")
	}
	at, err := time.Parse(time.RFC3339, text(doc, "signed_at"))
	if err != nil {
		return none, bad
	}
	when := signedAt{at, at, at}
	if off, there := doc["clock_offset_s"]; there && off != nil {
		n, ok := off.(json.Number)
		s, err := n.Float64()
		if !ok || err != nil || s > offsetMax.Seconds() || s < -offsetMax.Seconds() {
			return none, Error("approval_clock")
		}
		when.at = at.Add(time.Duration(s * float64(time.Second)))
		if s > 0 {
			when.late = when.at
		} else {
			when.early = when.at
		}
	}
	return when, nil
}

// follow goes along the chain from what this PC knows. A removed phone cannot add anything to a PC that has read its removal.
// fresh: the file comes from the network, so nothing in it may be from the future. The error notHere comes with what holds till then.
func follow(t Trust, chain []Link, c Config, now time.Time, fresh bool) (Trust, error) {
	if len(chain) > chainMax {
		return t, Error("chain_broken")
	}
	t = t.learned(chain, now)
	for _, link := range chain {
		next, err := link.phones(c)
		if err != nil {
			return t, err
		}
		if next.Serial <= t.Phones.Serial { // older than what this PC knows, or the same
			continue
		}
		if !next.valid(c) {
			return t, Error("chain_broken")
		}
		if link.Second != nil {
			if t, err = t.replaceOwner(link, next, c, now, fresh); err != nil {
				return t, err
			}
			continue
		}
		before, since, err := t.before(next, c, now)
		if err != nil {
			return t, err
		}
		if link.Stop != nil || (before.Admin != "" && next.Admin == "") { // two people, once there were two; a swap is one step
			return t, Error("chain_broken")
		}
		when, err := link.Approval.check([]string{before.Owner}, keyPhones, next.Shown())
		if err != nil {
			return t, err
		}
		if when.late.Before(since) { // signed by the new phone before it counted, also when this PC reads it much later
			return t, Error("chain_broken")
		}
		if err := inTime(when.at, next.Serial, now, fresh); err != nil {
			return t, err
		}
		t = Trust{Phones: next}
		if next.Owner == before.Owner {
			t.Since = since
		}
	}
	return t, nil
}

// learned gives Since where it is missing (the phones came with a setup file, or an older updater kept them). The file still says it: from
// the known list back, over lists of the same owner, to the step that brought that phone; the two who signed it stand in it too. Each list
// names the SHA-256 of the one before it, so nobody can slip in another. A step whose times no PC would take now teaches nothing, nor does
// one that the two signed over a list which the owner's phone had brought.
func (t Trust) learned(chain []Link, now time.Time) Trust {
	if !t.Since.IsZero() {
		return t
	}
	steps := stepsOf(chain)
	for sum := t.Phones.Sum(); ; {
		step, there := steps[sum]
		if !there || step.phones.Owner != t.Phones.Owner { // whoever got the place from the owner before always counted
			return t
		}
		before, there := steps[step.phones.Prev]
		if step.link.Second == nil || there && !step.phones.replaces(before.phones) {
			sum = step.phones.Prev
			continue
		}
		one, two, err := step.link.signedBy(step.phones)
		if err != nil || inTime(one.at, step.phones.Serial, now, true) != nil || inTime(two.at, step.phones.Serial, now, true) != nil {
			return t
		}
		t.Since = countsFrom(one, two)
		return t.sound()
	}
}

// sound drops a replacement that was signed before the owner's phone counted, held from a time when this PC did not know that moment.
func (t Trust) sound() Trust {
	if t.Recovery == nil || t.Since.IsZero() {
		return t
	}
	next, err := t.Recovery.phones(Config{})
	if err == nil {
		var one, two signedAt
		if one, two, err = t.Recovery.signedBy(next); err == nil && !countsFrom(one, two).Add(-recoveryWait).Before(t.Since) {
			return t
		}
	}
	t.Recovery, t.Wait = nil, Wait{}
	return t
}

// step is a link that was read.
type step struct {
	link   Link
	phones Phones
}

// stepsOf gives the chain's lists of phones by their sums; of two links with the same list the first, which is the one a reader takes.
func stepsOf(chain []Link) map[string]step {
	steps := map[string]step{}
	for _, link := range chain {
		p, err := link.phones(Config{})
		if _, twice := steps[p.Sum()]; err == nil && !twice {
			steps[p.Sum()] = step{link, p}
		}
	}
	return steps
}

// ancestor says whether this list is one that this PC's own list comes from, or is that one. Each list names the SHA-256 of the one
// before it, so nobody can slip in another. now: the one that counts.
func (t Trust) ancestor(sum string, now Phones, chain []Link) bool {
	if sum == now.Sum() || sum == t.Phones.Sum() {
		return true
	}
	lists := stepsOf(chain)
	for at, steps := t.Phones.Prev, 0; at != "" && steps <= chainMax; steps++ {
		if at == sum {
			return true
		}
		at = lists[at].phones.Prev
	}
	return false
}

func (l Link) phones(c Config) (Phones, error) {
	var p Phones
	data, err := decode(base64.StdEncoding, l.List)
	if err != nil || !readExact(data, &p) {
		return p, Error("chain_broken")
	}
	return p, nil
}

// before gives the list that next follows, and since when that one counts: the last list an owner's phone signed, or the one
// with the owner's new phone once its hours are over. While that one stands, nothing else follows the old list.
func (t Trust) before(next Phones, c Config, now time.Time) (Phones, time.Time, error) {
	if p, from, stands := t.newOwner(c); stands {
		switch {
		case next.Prev != p.Sum():
			return p, from, Error("chain_broken")
		case !t.waited(from, now):
			return p, from, notHere
		}
		return p, from, nil
	}
	if next.Prev != t.Phones.Sum() {
		return t.Phones, t.Since, Error("chain_broken")
	}
	return t.Phones, t.Since, nil
}

// waited: 24 hours after the phones signed, and 24 hours after this PC read it.
func (t Trust) waited(from, now time.Time) bool {
	return t.Wait.Waited >= recoveryWait && !now.Before(from)
}

// replaceOwner reads the owner's new phone: signed by the administrator and the second one, nothing else changed.
func (t Trust) replaceOwner(link Link, next Phones, c Config, now time.Time, fresh bool) (Trust, error) {
	begins := Wait{Read: now, Seen: now}
	if known := t.Recovery; known != nil {
		was, err := known.phones(c)
		switch {
		case err != nil:
			return t, err
		case link.List == known.List && link.Stop == nil:
			// This PC's own hours are over and it reads no stop: the change is final here, and this step is never read again. The time
			// in a stop is its signer's word, so later nothing could tell one of today from one of then.
			if _, from, stands := t.newOwner(c); stands && t.waited(from, now) {
				return Trust{Phones: next, Since: from}, nil
			}
			return t, nil // and a file that leaves a known stop out takes none back
		case link.List == known.List:
			from, stop, err := t.verify(link, next, now, fresh)
			if err != nil {
				return t, err
			}
			// The hours are over, but this PC has read no file since: a stop that says it was signed in time still holds.
			if own := t.Wait.Read.Add(recoveryWait); own.After(from) {
				from = own
			}
			if known.Stop == nil && t.waited(from, now) && !stop.Before(from) {
				return t, Error("chain_broken")
			}
			t.Recovery = &link
			return t, nil
		case next.Serial <= was.Serial:
			return t, nil
		case known.Stop == nil: // on top of one that stands
			before, since, err := t.before(next, c, now)
			if err != nil {
				return t, err
			}
			after := Trust{Phones: before, Since: since}
			from, _, err := after.verify(link, next, now, fresh)
			if err != nil {
				return t, err
			}
			if from.Add(-recoveryWait).Before(since) {
				return t, Error("chain_broken")
			}
			after.Recovery, after.Wait = &link, begins
			return after, nil
		}
	}
	from, _, err := t.verify(link, next, now, fresh)
	if err != nil {
		return t, err
	}
	if from.Add(-recoveryWait).Before(t.Since) { // as above, once the one before it is final here
		return t, Error("chain_broken")
	}
	t.Recovery, t.Wait = &link, begins
	return t, nil
}

// verify gives the time from which next counts after t.Phones by the phones' own times, and when it was stopped. Any of the three
// phones of t.Phones may sign the stop, so nobody who was taken off before, and not the new phone.
func (t Trust) verify(link Link, next Phones, now time.Time, fresh bool) (from, stopped time.Time, err error) {
	p := t.Phones
	if !next.replaces(p) || next.Prev != p.Sum() || link.Second == nil {
		return from, stopped, Error("chain_broken")
	}
	one, two, err := link.signedBy(next) // next has the same two as p
	if err != nil {
		return from, stopped, err
	}
	for _, each := range []signedAt{one, two} {
		if err := inTime(each.at, next.Serial, now, fresh); err != nil {
			return from, stopped, err
		}
	}
	if link.Stop != nil {
		stop, err := link.Stop.check([]string{p.Owner, p.Admin, p.Helper}, keyStop, next.shownStop())
		if err != nil {
			return from, stopped, err
		}
		stopped = stop.early
	}
	return countsFrom(one, two), stopped, nil
}

// replaces: only the owner's phone is another one than in the list before.
func (p Phones) replaces(before Phones) bool {
	return before.Admin != "" && before.Helper != "" && p.Admin == before.Admin && p.Helper == before.Helper && p.Owner != before.Owner
}

// signedBy: when the administrator and the second one signed the owner's new phone.
func (l Link) signedBy(next Phones) (one, two signedAt, err error) {
	if one, err = l.Approval.check([]string{next.Admin}, keyRecovery, next.shownRecovery()); err != nil {
		return one, two, err
	}
	two, err = l.Second.check([]string{next.Helper}, keyRecovery, next.shownRecovery())
	return one, two, err
}

// countsFrom: 24 hours after the later of the two; in UTC, whatever zone the phones name, because it is kept.
func countsFrom(one, two signedAt) time.Time {
	if two.late.After(one.late) {
		one = two
	}
	return one.late.UTC().Add(recoveryWait)
}

// newOwner gives the list with the owner's new phone and the time it counts from; false when there is none, or it was stopped.
func (t Trust) newOwner(c Config) (Phones, time.Time, bool) {
	if t.Recovery == nil || t.Recovery.Stop != nil {
		return Phones{}, time.Time{}, false
	}
	next, err := t.Recovery.phones(c)
	if err != nil || !next.valid(c) {
		return Phones{}, time.Time{}, false
	}
	from, _, err := t.verify(*t.Recovery, next, time.Time{}, false)
	return next, from, err == nil
}

// now is the list of phones that counts at this time.
func (t Trust) now(c Config, now time.Time) Phones {
	if p, from, stands := t.newOwner(c); stands && t.waited(from, now) {
		return p
	}
	return t.Phones
}

// newer says whether t knows more than o; both begin with the same package.
func (t Trust) newer(o Trust, c Config) bool {
	rank := func(t Trust) (int64, int64, bool) {
		if t.Recovery == nil {
			return t.Phones.Serial, 0, false
		}
		p, _ := t.Recovery.phones(c)
		return t.Phones.Serial, p.Serial, t.Recovery.Stop != nil
	}
	taught := false
	if t.Phones.Serial == o.Phones.Serial { // what one holds beside its phones counts only as far as it fits the moment that the other has learned
		taught = o.Since.IsZero() && !t.Since.IsZero()
		if taught {
			o.Since = t.Since
		} else if t.Since.IsZero() {
			t.Since = o.Since
		}
		t, o = t.sound(), o.sound()
	}
	a, b, stopped := rank(t)
	x, y, was := rank(o)
	switch {
	case a != x:
		return a > x
	case b != y:
		return b > y
	case stopped != was:
		return stopped
	}
	return t.Wait.Waited > o.Wait.Waited || (t.Wait.Waited == o.Wait.Waited && taught)
}

// inTime: nothing from the future, neither by the phone's clock nor by the serial.
func inTime(at time.Time, serial int64, now time.Time, fresh bool) error {
	if fresh && at.After(now.Add(clockLeeway)) {
		return Error("list_not_yet")
	}
	if serial > at.Add(serialAhead).Unix() {
		return Error("list_invalid")
	}
	return nil
}

// Publish puts the file together that the PCs read.
func Publish(l List, a Approval, chain []Link) []byte {
	if chain == nil {
		chain = []Link{}
	}
	return bytes.Join([][]byte{[]byte(listHead), written(envelope{chain, a}), written(l)}, []byte("\n"))
}

// chainOf gives the chain of a file that was read already.
func chainOf(data []byte) []Link {
	var e envelope
	if parts := bytes.SplitN(data, []byte("\n"), 3); len(parts) == 3 {
		readExact(parts[1], &e)
	}
	return e.Chain
}

// NewLink is one approved list of phones, ready for the chain.
func NewLink(p Phones, a Approval) Link {
	return Link{List: base64.StdEncoding.EncodeToString(written(p)), Approval: a}
}

// NewOwner is the owner's new phone, ready for the chain; stop may be nil.
func NewOwner(p Phones, admin, helper Approval, stop *Approval) Link {
	l := NewLink(p, admin)
	l.Second, l.Stop = &helper, stop
	return l
}

package wcu

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// The owner's phone is lost (guide "Updates approved on a phone", section 4): the administrator and the second one put in the
// new one together. Every test here begins with a PC that knows the list with all three.

type lost struct {
	*testing.T
	c                           Config
	owner, admin, helper, fresh *Phone
	first, all, new             Phones
	begin                       Link // the step to `all`
	l                           List
	at                          time.Time // when both have signed the new phone
}

func newLost(t *testing.T) *lost {
	w := &lost{T: t, owner: NewPhone(), admin: NewPhone(), helper: NewPhone(), fresh: NewPhone(), at: day}
	w.first = TrustedPhones("stand-in", "stable", 1, w.owner)
	w.c = Config{Product: "stand-in", Channel: "stable", Phones: w.first}
	w.all = w.first.Next(day.Add(-100*time.Hour).Unix(), w.owner, w.admin, w.helper)
	w.begin = NewLink(w.all, w.owner.ApprovePhones(w.all, day.Add(-100*time.Hour)))
	w.new = w.all.Next(day.Add(-2*time.Hour).Unix(), w.fresh, w.admin, w.helper)
	return w
}

// step is the owner's new phone, signed by both; the later signature is `w.at`.
func (w *lost) step(stop *Approval) Link {
	return NewOwner(w.new, w.admin.ApproveNewOwner(w.new, w.at.Add(-time.Hour)), w.helper.ApproveNewOwner(w.new, w.at), stop)
}

func (w *lost) stop(at time.Time) *Approval { a := w.owner.StopNewOwner(w.new, at); return &a }

// reads is a PC that has known each step of the file for a day already; once is one that reads it for the first time.
func (w *lost) reads(known Trust, by *Phone, now time.Time, chain ...Link) (Trust, error) {
	for {
		trust, err := w.once(known, by, now, chain...)
		if trust.Recovery == nil || trust.Recovery.Stop != nil || trust.Wait.Waited >= waits {
			return trust, err
		}
		known = waited(trust, now)
	}
}

func waited(t Trust, now time.Time) Trust {
	t.Wait = Wait{Read: now.Add(-waits), Waited: waits, Seen: now, Boot: waits}
	return t
}

// once gives a PC that knows `known` a file with these steps and an update approved by `by`, at the PC's time `now`.
func (w *lost) once(known Trust, by *Phone, now time.Time, chain ...Link) (Trust, error) {
	l := List{V: 2, Product: "stand-in", Channel: "stable", Serial: now.Unix(), Version: "1.2.0", Issued: now.Truncate(time.Second),
		Expires: now.Truncate(time.Second).AddDate(0, 0, 60), Package: Package{"wc-1.2.0.zip", 1000, strings.Repeat("ab", 32)}}
	_, trust, err := ReadList(Publish(l, by.Approve(l, now), append([]Link{w.begin}, chain...)), w.c, known, now)
	return trust, err
}

func (w *lost) want(what string, trust Trust, now time.Time, owner *Phone) {
	w.Helper()
	if trust.now(w.c, now).Owner != owner.Public() {
		w.Errorf("%s: another owner's phone counts", what)
	}
}

const waits = 24 * time.Hour

// Two phones whose clocks were set back, or a server that says so: the PC counts its own 24 hours from its first reading.
func TestThePCCountsTheHoursItself(t *testing.T) {
	w := newLost(t)
	now := w.at.Add(25 * time.Hour) // the real time; both signatures say 25 hours less
	start := Trust{Phones: w.first}
	trust, err := w.once(start, w.fresh, now, w.step(nil))
	code(t, "read for the first time", err, "approval_unknown")
	w.want("read for the first time", trust, now, w.owner)
	_, err = w.once(start, w.admin, now, w.step(nil))
	code(t, "the administrator goes on", err, "ok")
	// The old phone stops it now, a day after the time in the signatures.
	stopped, err := w.once(trust, w.owner, now.Add(time.Hour), w.step(w.stop(now.Add(time.Hour))))
	code(t, "stopped within the PC's hours", err, "ok")
	w.want("stopped within the PC's hours", stopped, now.Add(3*waits), w.owner)
	// The same stop reaches a PC that was off meanwhile, so the new phone counts there, but it has read no file since.
	w.want("counted", waited(trust, now), now, w.fresh)
	late, err := w.once(waited(trust, now.Add(waits)), w.owner, now.Add(waits), w.step(w.stop(now.Add(time.Hour))))
	code(t, "the stop comes after the PC's hours", err, "ok")
	w.want("the stop comes after the PC's hours", late, now.Add(waits), w.owner)

	// The hours of this PC: {its clock from the first reading on, Windows' own count}. Never less than what really went by.
	h := time.Hour
	for _, c := range []struct {
		what  string
		ticks [][2]time.Duration
		want  bool
	}{
		{"a day", [][2]time.Duration{{24 * h, 25 * h}}, true},
		{"a second less", [][2]time.Duration{{24*h - time.Second, 25*h - time.Second}}, false},
		{"every hour", [][2]time.Duration{{8 * h, 9 * h}, {16 * h, 17 * h}, {24 * h, 25 * h}}, true},
		{"the clock is set ahead", [][2]time.Duration{{48 * h, 2 * h}}, false},
		{"ahead, back, and ahead again", [][2]time.Duration{{48 * h, 2 * h}, {2 * h, 3 * h}, {50 * h, 4 * h}}, false},
		{"set back, but a day went by", [][2]time.Duration{{-5 * h, 13 * h}, {-4 * h, 25 * h}, {25 * h, 26 * h}}, true},
		{"off over night", [][2]time.Duration{{8 * h, 9 * h}, {20 * h, h}, {24 * h, 5 * h}}, true},
		{"started anew, 23 hours", [][2]time.Duration{{8 * h, 9 * h}, {23 * h, h}}, false},
		{"started anew with a clock that is behind", [][2]time.Duration{{8 * h, 9 * h}, {-900 * h, h}, {9 * h, 2 * h}}, false},
		{"started anew behind twice, then put right", [][2]time.Duration{{8 * h, 9 * h}, {-900 * h, h}, {-899 * h, h / 2}, {9 * h, h}}, false},
	} {
		got := trust
		got.Wait.Boot = h
		var clock time.Time
		for _, tick := range c.ticks {
			clock = now.Add(tick[0])
			got = got.passed(clock, tick[1])
		}
		if (got.now(w.c, clock).Owner == w.fresh.Public()) != c.want {
			t.Errorf("%s: waited %s", c.what, got.Wait.Waited)
		}
	}
	// What follows the new phone waits with it, and what came before holds.
	after := w.new.Next(now.Add(-time.Hour).Unix(), w.fresh, NewPhone(), w.helper)
	next := NewLink(after, w.fresh.ApprovePhones(after, now.Add(-time.Hour/2)))
	trust, err = w.once(start, w.fresh, now, w.step(nil), next)
	code(t, "signed by a phone that does not count here yet", err, "list_not_yet")
	_, err = w.once(start, w.admin, now, w.step(nil), next)
	code(t, "by one that counts", err, "ok")
	trust, err = w.once(waited(trust, now), w.fresh, now, w.step(nil), next)
	code(t, "a day later", err, "ok")
	if trust.Phones.Sum() != after.Sum() {
		t.Error("the list after the new phone does not count a day later")
	}
}

// Once a PC has waited its own 24 hours and then read a file without a stop, the change is final there. The time in a stop is its
// signer's word: a thief with the old phone sets the clock back, and the lost phone would count again.
func TestNoStopOnceTheChangeIsFinal(t *testing.T) {
	w := newLost(t)
	h := time.Hour
	known, err := w.once(Trust{Phones: w.first}, w.admin, w.at, w.step(nil))
	code(t, "read", err, "ok")
	next := w.all.Next(w.at.Add(9*waits).Unix(), w.owner, NewPhone(), w.helper)
	thief := NewLink(next, w.owner.ApprovePhones(next, w.at.Add(9*waits)))
	stops := map[string]*Approval{"the old phone": w.stop(w.at.Add(h)), "the administrator": ptr(w.admin.StopNewOwner(w.new, w.at.Add(h))),
		"the helper": ptr(w.helper.StopNewOwner(w.new, w.at.Add(h)))}

	// 23 hours, and a file without a stop: nothing is final, each of the three still stops it.
	early := known.passed(w.at.Add(23*h), known.Wait.Boot+23*h)
	early, err = w.once(early, w.admin, w.at.Add(23*h), w.step(nil))
	code(t, "after 23 hours", err, "ok")
	for who, stop := range stops {
		got, err := w.once(early, w.owner, w.at.Add(23*h), w.step(stop))
		code(t, who+" after 23 hours", err, "ok")
		w.want(who+" after 23 hours", got, w.at.Add(9*waits), w.owner)
	}
	// The hours are over, and the first file after them brings the stop, signed in time: it holds, as agreed.
	late := early.passed(w.at.Add(30*h), early.Wait.Boot+7*h)
	got, err := w.once(late, w.owner, w.at.Add(30*h), w.step(stops["the helper"]))
	code(t, "the first file after the hours has the stop", err, "ok")
	w.want("the first file after the hours has the stop", got, w.at.Add(9*waits), w.owner)

	// The first file after them has none: final, for every later file, after a restart, whatever the clock says.
	final, err := w.once(late, w.fresh, w.at.Add(30*h), w.step(nil))
	code(t, "the first file after the hours has no stop", err, "ok")
	s := &Store{Root: t.TempDir()}
	if err := s.writeJSON(phonesIn, late); err != nil {
		t.Fatal(err)
	}
	if err := s.keepPhones(w.c, final); err != nil {
		t.Fatal(err)
	}
	c := w.c
	c.Phones = w.all // an update came with a list from before the change
	for what, now := range map[string]time.Time{"soon": w.at.Add(31 * h), "ten days later": w.at.Add(10 * waits), "with the clock set back": w.at.Add(2 * h)} {
		for boot, pc := range map[string]Trust{"": final, ", started anew": s.trust(c).passed(now, h)} {
			w.want(what+boot, pc, now, w.fresh)
			for who, stop := range stops {
				got, err := w.once(pc, w.fresh, now, w.step(stop))
				code(t, who+" "+what+boot, err, "ok")
				w.want(who+" "+what+boot, got, now, w.fresh)
				_, err = w.once(pc, w.owner, now, w.step(stop))
				code(t, "the lost phone's update "+what+boot, err, "approval_unknown")
			}
			if what == "ten days later" {
				got, err := w.once(pc, w.owner, now, w.step(stops["the old phone"]), thief)
				code(t, "the lost phone's own list"+boot, err, "chain_broken")
				w.want("the lost phone's own list"+boot, got, now, w.fresh)
			}
		}
	}
}

// Once a list has an administrator, the PC takes none without: a real site always has two people.
func TestNoListWithoutTheAdministratorAnyMore(t *testing.T) {
	w := newLost(t)
	other := NewPhone()
	by := func(p Phones) error {
		return second(w.once(Trust{Phones: w.first}, w.owner, w.at, NewLink(p, w.owner.ApprovePhones(p, w.at))))
	}
	code(t, "the owner alone", by(w.all.Next(w.at.Unix(), w.owner)), "chain_broken")
	code(t, "the owner and the second one", by(w.all.Next(w.at.Unix(), w.owner, nil, w.helper)), "chain_broken")
	code(t, "another owner alone", by(w.all.Next(w.at.Unix(), other)), "chain_broken")
	code(t, "a swap", by(w.all.Next(w.at.Unix(), w.owner, other, w.helper)), "ok")
	code(t, "no second one", by(w.all.Next(w.at.Unix(), w.owner, w.admin)), "ok")
}

// An update brings no phones: only a setup file does, which a person starts at the PC.
func TestAnUpdateBringsNoOtherPhones(t *testing.T) {
	w := installed(t)
	data, _ := json.Marshal(w.conf)
	old, _ := ParseConfig(data)
	owner, admin, thief := w.phone, NewPhone(), NewPhone()
	with := func(p Phones) { w.conf["trusted_phones"] = p }
	all := old.Phones.Next(day.Add(-9*time.Hour).Unix(), owner, admin)
	later := all.Next(day.Add(-8*time.Hour).Unix(), owner, thief)
	chain := []Link{NewLink(all, owner.ApprovePhones(all, day.Add(-9*time.Hour)))}
	put := func(version string, by *Phone, chain ...Link) {
		pack := zipOf(t, w.contentsOf(version, "good"))
		l := w.list(version, pack)
		w.files["updates.list"], w.files[l.Package.Name] = Publish(l, by.Approve(l, l.Issued), chain), pack
	}
	for what, p := range map[string]Phones{
		"another beginning, with a higher serial": TrustedPhones("stand-in", "stable", day.Unix(), thief, NewPhone()),
		"another beginning, with a lower one":     TrustedPhones("stand-in", "stable", 1, thief, NewPhone()),
		"a later list that nobody signed":         later,
	} {
		with(p)
		put("1.1.0", admin, chain...)
		code(t, what, do(w.store, w.fetch, "check"), "package_phones")
		w.must("launch")
		if w.current().Current != "1.0.0" || w.has(readyIn) || w.store.trust(old).Phones.Sum() != all.Sum() {
			t.Fatal(what, "was taken")
		}
	}
	// The first list, two steps ago, is one of ours; it does not bring the phones of then back.
	third := all.Next(day.Add(-7*time.Hour).Unix(), owner, admin, NewPhone())
	chain = append(chain, NewLink(third, owner.ApprovePhones(third, day.Add(-7*time.Hour))))
	with(old.Phones)
	put("1.1.0", admin, chain...)
	w.must("check", "launch")
	c, _ := w.store.config("1.1.0")
	if w.current().Current != "1.1.0" || w.store.trust(c).Phones.Sum() != third.Sum() {
		t.Error("an update with an older list of ours")
	}

	// A setup file that knows more than the next update's package: nothing goes back either.
	w = installed(t)
	owner = w.phone
	first := w.conf["trusted_phones"]
	all = first.(Phones).Next(day.Add(-9*time.Hour).Unix(), owner, admin)
	with(all)
	w.must("setup " + w.setupFile("1.1.0", "good"))
	with(first.(Phones))
	put("1.2.0", admin, NewLink(all, owner.ApprovePhones(all, day.Add(-9*time.Hour))))
	w.must("check", "launch")
	if c, _ := w.store.config("1.2.0"); w.current().Current != "1.2.0" || w.store.trust(c).Phones.Sum() != all.Sum() {
		t.Error("the update brought the older phones back")
	}
}

// The wait lies on the disk: a new start of the updater and an update of the client do not begin it again, and do not end it.
func TestTheWaitOutlivesARestart(t *testing.T) {
	w := newLost(t)
	pc := installed(t)
	pc.store.writeJSON(phonesIn, Trust{Phones: w.first})
	at := func(clock time.Duration, boot string) string {
		os.WriteFile(filepath.Join(pc.dir, "uptime"), []byte(boot), 0o600)
		now, signed := w.at.Add(clock), w.at.Add(30*time.Hour)
		l := List{V: 2, Product: "stand-in", Channel: "stable", Serial: signed.Unix(), Version: "1.0.0", Issued: signed, Expires: signed.AddDate(0, 0, 60),
			Package: Package{"wc-1.0.0.zip", 1000, strings.Repeat("ab", 32)}}
		pc.files["updates.list"] = Publish(l, w.admin.Approve(l, signed), []Link{w.begin, w.step(nil)})
		s := &Store{Root: pc.store.Root, Host: pc.store.Host}
		if _, err := s.Check(context.Background(), pc.fetch, now); err != nil {
			t.Fatal(clock, err)
		}
		c, _ := s.config("1.0.0")
		for who, p := range map[string]*Phone{"old": w.owner, "new": w.fresh} {
			if s.trust(c).now(c, now).Owner == p.Public() {
				return who
			}
		}
		return "?"
	}
	h := time.Hour
	for _, c := range []struct {
		clock      time.Duration
		boot, want string
	}{{30 * h, "5h", "old"}, {40 * h, "15h", "old"}, {900 * h, "16h", "old"}, {53 * h, "28h", "old"}, {54 * h, "29h", "new"}, {55 * h, "1h", "new"}} {
		if got := at(c.clock, c.boot); got != c.want {
			t.Errorf("after %s: the %s phone counts", c.clock, got)
		}
	}
}

func TestTheOwnersNewPhone(t *testing.T) {
	w := newLost(t)
	start := Trust{Phones: w.first}
	early, late := w.at.Add(waits-time.Second), w.at.Add(waits)
	trust, err := w.reads(start, w.admin, early, w.step(nil))
	code(t, "the administrator goes on in the 24 hours", err, "ok")
	w.want("a second too early", trust, early, w.owner)
	_, err = w.reads(start, w.fresh, early, w.step(nil))
	code(t, "the new phone before its time", err, "approval_unknown")
	trust, err = w.reads(start, w.fresh, late, w.step(nil))
	code(t, "the new phone after 24 hours", err, "ok")
	w.want("after 24 hours", trust, late, w.fresh)
	_, err = w.reads(start, w.owner, late, w.step(nil))
	code(t, "the lost phone after 24 hours", err, "approval_unknown")
	_, err = w.reads(start, w.admin, late, w.step(nil))
	code(t, "the administrator still counts", err, "ok")

	// The new phone changes the list like every owner's: a PC that was off for weeks takes all of it at once.
	after := w.new.Next(late.Add(time.Hour).Unix(), w.fresh, w.helper)
	next := NewLink(after, w.fresh.ApprovePhones(after, late.Add(time.Hour)))
	weeks := w.at.AddDate(0, 0, 40)
	trust, err = w.reads(start, w.helper, weeks, w.step(nil), next)
	code(t, "weeks later", err, "ok")
	if trust.Phones.Sum() != after.Sum() || trust.Recovery != nil {
		t.Error("the list after the new phone is not the one that is kept")
	}
	_, err = w.reads(trust, w.owner, weeks, w.step(nil), next)
	code(t, "the lost phone, weeks later", err, "approval_unknown")
	// The lost phone cannot sign a list any more, nor the new one before it counts.
	over := w.all.Next(late.Add(time.Hour).Unix(), w.owner)
	_, err = w.reads(start, w.owner, weeks, w.step(nil), NewLink(over, w.owner.ApprovePhones(over, late.Add(time.Hour))))
	code(t, "a list by the lost phone", err, "chain_broken")
	hasty := w.new.Next(w.at.Add(time.Hour).Unix(), w.fresh)
	_, err = w.reads(start, w.fresh, weeks, w.step(nil), NewLink(hasty, w.fresh.ApprovePhones(hasty, w.at.Add(time.Hour))))
	code(t, "the new phone signed too early", err, "chain_broken")
}

func TestNobodyPutsInAnOwnersPhoneAlone(t *testing.T) {
	w := newLost(t)
	now := w.at.Add(2 * waits)
	both := func(p Phones, one, two *Phone) Link {
		return NewOwner(p, one.ApproveNewOwner(p, w.at), two.ApproveNewOwner(p, w.at), nil)
	}
	thief := NewPhone()
	good := w.step(nil)
	other := w.all.Next(w.new.Serial, thief, w.admin, w.helper)
	alone, twice, swapped := good, good, good
	alone.Second = nil
	twice.Second = &good.Approval
	swapped.Approval, swapped.Second = *good.Second, &good.Approval
	purpose := NewOwner(w.new, w.admin.ApprovePhones(w.new, w.at), w.helper.ApproveNewOwner(w.new, w.at), nil)
	mixed := NewOwner(w.new, w.admin.ApproveNewOwner(w.new, w.at), w.helper.ApproveNewOwner(other, w.at), nil)
	ordinary := NewLink(w.new, w.helper.ApproveNewOwner(w.new, w.at))
	for _, c := range []struct {
		what string
		step Link
		want string
	}{
		{"one signature", alone, "approval_unknown"},
		{"the administrator twice", twice, "approval_unknown"},
		{"the two in each other's place", swapped, "approval_unknown"},
		{"a stranger beside the administrator", both(w.new, w.admin, thief), "approval_unknown"},
		{"a stranger beside the helper", both(w.new, thief, w.helper), "approval_unknown"},
		{"the lost phone beside the administrator", both(w.new, w.admin, w.owner), "approval_unknown"},
		{"the new phone beside the administrator", both(w.new, w.admin, w.fresh), "approval_unknown"},
		{"an approval for a change of the list", purpose, "approval_other"},
		{"the helper signed another phone", mixed, "approval_other"},
		{"the helper alone", ordinary, "approval_unknown"},
		{"another administrator with it", both(w.all.Next(w.new.Serial, w.fresh, thief, w.helper), w.admin, w.helper), "chain_broken"},
		{"another helper with it", both(w.all.Next(w.new.Serial, w.fresh, w.admin, thief), w.admin, w.helper), "chain_broken"},
		{"no helper left", both(w.all.Next(w.new.Serial, w.fresh, w.admin), w.admin, w.helper), "chain_broken"},
		{"the same owner", both(w.all.Next(w.new.Serial, w.owner, w.admin, w.helper), w.admin, w.helper), "chain_broken"},
		{"the administrator as the owner", both(w.all.Next(w.new.Serial, w.admin, w.admin, w.helper), w.admin, w.helper), "chain_broken"},
		{"after another list", both(w.first.Next(w.new.Serial, w.fresh, w.admin, w.helper), w.admin, w.helper), "chain_broken"},
	} {
		trust, err := w.reads(Trust{Phones: w.first}, w.admin, now, c.step)
		code(t, c.what, err, c.want)
		w.want(c.what, trust, now, w.owner)
	}
	// Without a helper on the list nobody can.
	w.all = w.first.Next(w.all.Serial, w.owner, w.admin)
	w.begin = NewLink(w.all, w.owner.ApprovePhones(w.all, day.Add(-100*time.Hour)))
	p := w.all.Next(w.new.Serial, w.fresh, w.admin)
	_, err := w.reads(Trust{Phones: w.first}, w.admin, now, both(p, w.admin, w.admin))
	code(t, "one person as both", err, "chain_broken")
	// A test site: the owner alone.
	_, trust, err := ReadList(Publish(w.l, w.owner.Approve(w.l, day), []Link{both(w.first.Next(2, w.fresh), w.fresh, w.fresh)}), w.c, Trust{Phones: w.first}, day)
	code(t, "a test site", err, "chain_broken")
	w.want("a test site", trust, now, w.owner)
}

func TestTheOldPhoneStopsIt(t *testing.T) {
	w := newLost(t)
	start := Trust{Phones: w.first}
	now := w.at.Add(3 * waits)
	stopped := w.step(w.stop(w.at.Add(waits - time.Minute)))
	trust, err := w.reads(start, w.owner, now, stopped)
	code(t, "stopped in the last minute", err, "ok")
	w.want("stopped", trust, now, w.owner)
	_, err = w.reads(start, w.fresh, now, stopped)
	code(t, "the phone that was stopped", err, "approval_unknown")

	// The PC was off when the hours ended: the new phone counts there, and the first file it reads then has the stop.
	hidden, err := w.once(start, w.admin, now, w.step(nil))
	code(t, "read without the stop", err, "ok")
	hidden = waited(hidden, now)
	w.want("the hours are over", hidden, now, w.fresh)
	trust, err = w.reads(hidden, w.owner, now, stopped)
	code(t, "the stop came late", err, "ok")
	w.want("the stop came late", trust, now, w.owner)
	// Once read, the stop stays, whatever the server leaves out later.
	for what, chain := range map[string][]Link{"without the stop": {w.step(nil)}, "without the whole step": nil} {
		again, err := w.reads(trust, w.fresh, now, chain...)
		code(t, what, err, "approval_unknown")
		w.want(what, again, now, w.owner)
	}
	// So does a replacement: leaving it out does not bring the lost phone back.
	again, err := w.reads(hidden, w.owner, now)
	code(t, "the step is left out later", err, "approval_unknown")
	w.want("the step is left out later", again, now, w.fresh)

	// After a stop the old owner's phone goes on with the list, and a second replacement is possible.
	next := w.all.Next(w.at.Add(2*waits).Unix(), w.owner, w.helper, w.admin)
	goesOn := NewLink(next, w.owner.ApprovePhones(next, w.at.Add(2*waits)))
	trust, err = w.reads(start, w.helper, now, stopped, goesOn)
	code(t, "the owner goes on", err, "ok")
	if trust.Phones.Sum() != next.Sum() {
		t.Error("the owner's later list does not count")
	}
	trust, err = w.reads(hidden, w.helper, now, stopped, goesOn)
	code(t, "the owner goes on, on a PC that had taken the new phone", err, "ok")
	if trust.Phones.Sum() != next.Sum() {
		t.Error("the PC did not come back")
	}
	second := NewPhone()
	p := w.all.Next(w.at.Add(waits).Unix(), second, w.admin, w.helper)
	redo := NewOwner(p, w.admin.ApproveNewOwner(p, w.at.Add(waits)), w.helper.ApproveNewOwner(p, w.at.Add(waits)), nil)
	trust, err = w.reads(start, w.admin, now, stopped, redo)
	code(t, "another new phone after the stop", err, "ok")
	w.want("another new phone after the stop", trust, now, second)
	again, err = w.reads(trust, w.fresh, now, w.step(nil)) // and the first one, replayed without its stop
	code(t, "the stopped one replayed", err, "approval_unknown")
	w.want("the stopped one replayed", again, now, second)

	hidden.Wait.Read = w.at
	for _, c := range []struct {
		what string
		stop *Approval
		want string
	}{
		{"too late", w.stop(w.at.Add(waits)), "chain_broken"},
		{"too late, by the administrator", ptr(w.admin.StopNewOwner(w.new, w.at.Add(waits))), "chain_broken"},
		{"too late, by the helper", ptr(w.helper.StopNewOwner(w.new, w.at.Add(waits))), "chain_broken"},
		{"by a stranger", ptr(NewPhone().StopNewOwner(w.new, w.at)), "approval_unknown"},
		{"of the administrator for another list", ptr(w.admin.StopNewOwner(p, w.at)), "approval_other"},
		{"that is the administrator's own approval", ptr(w.admin.ApproveNewOwner(w.new, w.at)), "approval_other"},
		{"by the new phone", ptr(w.fresh.StopNewOwner(w.new, w.at)), "approval_unknown"},
		{"of another list", ptr(w.owner.StopNewOwner(p, w.at)), "approval_other"},
		{"an approval as a stop", ptr(w.owner.ApproveNewOwner(w.new, w.at)), "approval_other"},
	} {
		_, err := w.reads(hidden, w.admin, now, w.step(c.stop))
		code(t, "a stop "+c.what, err, c.want)
	}
	odd := goesOn
	odd.Stop = w.stop(w.at)
	_, err = w.reads(start, w.admin, now, stopped, odd)
	code(t, "a stop where none belongs", err, "chain_broken")
}

func ptr(a Approval) *Approval { return &a }

// Each of the three phones on the list stops it alone (owner, 27 December 2026).
func TestAnyOfTheThreeStopsIt(t *testing.T) {
	for who, pick := range map[string]func(*lost) *Phone{
		"the old phone": func(w *lost) *Phone { return w.owner }, "the administrator": func(w *lost) *Phone { return w.admin },
		"the helper": func(w *lost) *Phone { return w.helper }} {
		w := newLost(t)
		start, now := Trust{Phones: w.first}, w.at.Add(3*waits)
		stopped := w.step(ptr(pick(w).StopNewOwner(w.new, w.at.Add(waits-time.Minute))))
		// The stop comes together with the change.
		trust, err := w.reads(start, w.owner, now, stopped)
		code(t, who+": together", err, "ok")
		w.want(who+": together", trust, now, w.owner)
		_, err = w.reads(start, w.fresh, now, stopped)
		code(t, who+": the stopped phone", err, "approval_unknown")
		// Afterwards, while the PC still waits, and when the new phone counted there already.
		for _, read := range []time.Time{w.at.Add(time.Hour), now} {
			known, err := w.once(start, w.admin, read, w.step(nil))
			code(t, who+": the change first", err, "ok")
			if read == now {
				known = waited(known, now)
			}
			trust, err = w.reads(known, w.owner, now, stopped)
			code(t, who+": afterwards", err, "ok")
			w.want(who+": afterwards", trust, now, w.owner)
		}
		// Before: a file that shows the change without the stop comes later.
		again, err := w.reads(trust, w.fresh, now, w.step(nil))
		code(t, who+": the stop first", err, "approval_unknown")
		w.want(who+": the stop first", again, now, w.owner)
		// It lies on the disk and holds after a start.
		s := &Store{Root: t.TempDir()}
		if err := s.writeJSON(phonesIn, trust); err != nil {
			t.Fatal(err)
		}
		if got := s.trust(w.c); got.Recovery == nil || got.now(w.c, now).Owner != w.owner.Public() {
			t.Error(who + ": not read back")
		}
	}
}

// Whoever was taken off the list stops nothing any more, whatever the time in the signature; nor does a stop count once the new
// phone has signed a list.
func TestWhoIsNotOnTheListStopsNothing(t *testing.T) {
	w := newLost(t)
	other := NewPhone()
	changed := w.all.Next(w.at.Add(-3*time.Hour).Unix(), w.owner, other, w.helper) // the administrator was replaced before
	step := NewLink(changed, w.owner.ApprovePhones(changed, w.at.Add(-3*time.Hour)))
	p := changed.Next(w.new.Serial, w.fresh, other, w.helper)
	replace := func(stop *Approval) Link {
		return NewOwner(p, other.ApproveNewOwner(p, w.at), w.helper.ApproveNewOwner(p, w.at), stop)
	}
	start, now := Trust{Phones: w.first}, w.at.Add(2*waits)
	for _, at := range []time.Time{w.at.Add(-4 * time.Hour), w.at.Add(time.Hour)} {
		_, err := w.reads(start, other, now, step, replace(ptr(w.admin.StopNewOwner(p, at))))
		code(t, "taken off before", err, "approval_unknown")
	}
	inTime := replace(ptr(other.StopNewOwner(p, w.at.Add(time.Hour))))
	trust, err := w.reads(start, other, now, step, inTime)
	code(t, "the present administrator", err, "ok")
	w.want("the present administrator", trust, now, w.owner)
	after := p.Next(w.at.Add(waits+time.Hour).Unix(), w.fresh, w.admin, w.helper)
	next := NewLink(after, w.fresh.ApprovePhones(after, w.at.Add(waits+time.Hour)))
	known, err := w.reads(start, w.fresh, now, step, replace(nil), next)
	code(t, "the new phone has changed the list", err, "ok")
	trust, err = w.reads(known, w.fresh, now, step, inTime, next)
	code(t, "a stop after that", err, "ok")
	w.want("a stop after that", trust, now, w.fresh)
}

func TestTwoReplacementsAtOnce(t *testing.T) {
	w := newLost(t)
	start := Trust{Phones: w.first}
	second := NewPhone()
	replace := func(before Phones, at time.Time) Link {
		p := before.Next(at.Unix(), second, w.admin, w.helper)
		return NewOwner(p, w.admin.ApproveNewOwner(p, at), w.helper.ApproveNewOwner(p, at), nil)
	}
	now := w.at.Add(5 * waits)
	trust, err := w.reads(start, w.admin, now, w.step(nil), replace(w.all, w.at.Add(time.Hour)))
	code(t, "two for the same list", err, "chain_broken")
	w.want("two for the same list", trust, now, w.fresh)
	// Signed before the first one counted: refused for good, on every PC alike once the first one counts there.
	tooSoon := []Link{w.step(nil), replace(w.new, w.at.Add(time.Hour))}
	trust, err = w.once(start, w.admin, now, tooSoon...)
	code(t, "on top of one that does not count yet", err, "ok")
	w.want("on top of one that does not count yet", trust, now, w.owner)
	trust, err = w.once(waited(trust, now), w.admin, now, tooSoon...)
	code(t, "on top of one that has just become final", err, "chain_broken")
	w.want("on top of one that has just become final", trust, now, w.fresh)
	_, err = w.once(trust, w.admin, now, tooSoon...)
	code(t, "on top of one that was final before", err, "chain_broken")
	_, err = w.once(Trust{Phones: w.new}, w.admin, now, tooSoon...)
	code(t, "on top of one that came with a setup file", err, "chain_broken")
	trust, err = w.reads(start, w.admin, now, w.step(nil), replace(w.new, w.at.Add(2*waits)))
	code(t, "on top of one that counts", err, "ok")
	w.want("on top of one that counts", trust, now, second)
	owners := w.all.Next(w.at.Add(time.Hour).Unix(), w.owner, w.admin)
	_, err = w.reads(start, w.admin, now, w.step(nil), NewLink(owners, w.owner.ApprovePhones(owners, w.at.Add(time.Hour))))
	code(t, "the owner's own change without a stop", err, "chain_broken")
}

// A PC whose phones came with a setup file does not know since when the owner's new phone counts. What it holds beside them has to fit once a
// file says it, also on the disk.
func TestTheMomentIsLearnedLater(t *testing.T) {
	w := newLost(t)
	now, second := w.at.Add(5*waits), NewPhone()
	p := w.new.Next(w.at.Add(time.Hour).Unix(), second, w.admin, w.helper)
	early := NewOwner(p, w.admin.ApproveNewOwner(p, w.at.Add(time.Hour)), w.helper.ApproveNewOwner(p, w.at.Add(time.Hour)), nil)
	held, err := w.once(Trust{Phones: w.new}, w.admin, now, early) // the file left out the step before
	code(t, "without the step before", err, "ok")
	if held = waited(held, now); held.now(w.c, now).Owner != second.Public() {
		t.Fatal("the example does not hold the second phone")
	}
	learned, err := w.once(held, w.fresh, now, w.step(nil))
	code(t, "the step before comes", err, "ok")
	w.want("the step before comes", learned, now, w.fresh)
	if learned.Recovery != nil || !learned.Since.Equal(w.at.Add(waits)) {
		t.Error("the held step is still there, or the moment is not")
	}
	s := &Store{Root: t.TempDir()}
	for _, disk := range []Trust{held, {Phones: held.Phones, Since: learned.Since, Recovery: held.Recovery, Wait: held.Wait}} {
		if err := s.writeJSON(phonesIn, disk); err != nil {
			t.Fatal(err)
		}
		if err := s.keepPhones(w.c, learned); err != nil {
			t.Fatal(err)
		}
		if got := s.trust(w.c); got.Recovery != nil || !got.Since.Equal(learned.Since) {
			t.Error("the disk still holds it")
		}
	}
	if held.newer(learned, w.c) {
		t.Error("what holds the early step counts as newer")
	}
	// Another list with the same serial hands its moment to nobody.
	other := w.new
	other.Prev = w.first.Sum()
	if (Trust{Phones: other, Since: learned.Since}).newer(held, w.c) {
		t.Error("the moment of another list was taken over")
	}
	// What was signed in time stays held.
	later := now.Add(-2 * time.Hour)
	p = w.new.Next(later.Unix(), second, w.admin, w.helper)
	good := NewOwner(p, w.admin.ApproveNewOwner(p, later), w.helper.ApproveNewOwner(p, later), nil)
	held, err = w.once(Trust{Phones: w.new}, w.admin, now, good)
	code(t, "a good one", err, "ok")
	learned, err = w.once(held, w.fresh, now, w.step(nil), good)
	code(t, "a good one, and the step before", err, "ok")
	if learned.Recovery == nil || learned.Since.IsZero() || !learned.newer(held, w.c) {
		t.Error("the good one is gone")
	}
}

func TestClocks(t *testing.T) {
	w := newLost(t)
	start := Trust{Phones: w.first}
	// The PC's clock is behind by hours: later. By days: nothing from the future, as ever.
	trust, err := w.reads(start, w.admin, w.at.Add(-5*time.Hour), w.step(nil))
	code(t, "5 hours behind", err, "ok")
	w.want("5 hours behind", trust, w.at.Add(-5*time.Hour), w.owner)
	_, err = w.reads(start, w.admin, w.at.Add(-3*waits), w.step(nil))
	code(t, "3 days behind", err, "list_not_yet")
	// Ahead over a new start of Windows: too early there. A stop in the next file takes it back; a file without one makes it final.
	ahead, err := w.once(start, w.admin, w.at.Add(2*waits), w.step(nil))
	code(t, "2 days ahead", err, "ok")
	ahead = waited(ahead, w.at.Add(2*waits))
	final, err := w.once(ahead, w.fresh, w.at.Add(2*waits), w.step(nil))
	code(t, "2 days ahead, the next file", err, "ok")
	w.want("ahead, and final", final, w.at.Add(time.Hour), w.fresh)
	trust, _ = w.once(ahead, w.owner, w.at.Add(2*waits+time.Hour), w.step(w.stop(w.at.Add(3*time.Hour))))
	w.want("ahead, and then the stop", trust, w.at.Add(3*waits), w.owner)
	// The clock is put right again: the new phone waits for its time.
	w.want("ahead, and then right", ahead, w.at.Add(time.Hour), w.owner)

	// A server that lies about the time makes no signature older: the later reading counts.
	sign := func(p *Phone, offset int) Approval {
		body, _ := json.Marshal(map[string]string{"before": "", "computer_request": "A", "key": keyRecovery, "page": approvalPage, "reason": "a test",
			"request_id": "test-1", "value": w.new.shownRecovery()})
		return p.SignBody(body, map[string]any{"user": "x", "method": approvalCall, "request_id": "test-1", "signed_at": w.at.Format(time.RFC3339), "clock_offset_s": offset})
	}
	for _, offset := range []int{-86400, 86400} {
		step := NewOwner(w.new, sign(w.admin, offset), sign(w.helper, offset), nil)
		_, err := w.reads(start, w.fresh, w.at.Add(waits-time.Minute), step)
		code(t, "the server lies to both phones", err, "approval_unknown")
	}
	step := NewOwner(w.new, sign(w.admin, -86400), sign(w.helper, 0), nil)
	trust, err = w.reads(start, w.fresh, w.at.Add(waits), step)
	code(t, "24 hours by the phones' own clocks", err, "ok")
	w.want("24 hours by the phones' own clocks", trust, w.at.Add(waits), w.fresh)
}

// The ownership is passed on, or the owner's new phone is ready while the old one still works: the old one signs it, at once.
func TestTheOwnerPassesItOn(t *testing.T) {
	w := newLost(t)
	p := w.all.Next(w.at.Unix(), w.admin, w.fresh, w.helper) // the administrator becomes the owner, somebody else the administrator
	trust, err := w.reads(Trust{Phones: w.first}, w.fresh, w.at, NewLink(p, w.owner.ApprovePhones(p, w.at)))
	code(t, "passed on", err, "ok")
	w.want("passed on", trust, w.at, w.admin)
	_, err = w.reads(trust, w.owner, w.at, NewLink(p, w.owner.ApprovePhones(p, w.at)))
	code(t, "the owner before", err, "approval_unknown")
}

// What the store keeps on the disk.
func TestThePhonesOnTheDisk(t *testing.T) {
	w := newLost(t)
	s := &Store{Root: t.TempDir()}
	now := w.at.Add(2 * waits)
	hidden, _ := w.once(Trust{Phones: w.first}, w.admin, now, w.step(nil))
	hidden = waited(hidden, now)
	stopped, _ := w.once(hidden, w.admin, now, w.step(w.stop(w.at)))
	final, _ := w.once(hidden, w.fresh, now, w.step(nil))
	if final.Phones.Sum() != w.new.Sum() || !final.newer(hidden, w.c) || !final.newer(stopped, w.c) || stopped.newer(final, w.c) {
		t.Error("the final one is newer than all")
	}
	if !stopped.newer(hidden, w.c) || hidden.newer(stopped, w.c) || hidden.newer(hidden, w.c) || !hidden.newer(Trust{Phones: w.all}, w.c) {
		t.Error("which one is newer")
	}
	for _, trust := range []Trust{hidden, stopped} {
		if err := s.writeJSON(phonesIn, trust); err != nil {
			t.Fatal(err)
		}
		if got := s.trust(w.c); got.now(w.c, now).Sum() != trust.now(w.c, now).Sum() || (got.Recovery == nil) {
			t.Error("not read back")
		}
	}
	bad := hidden
	link := *hidden.Recovery
	link.Second = &link.Approval
	bad.Recovery = &link
	s.writeJSON(phonesIn, bad)
	if got := s.trust(w.c); got.Recovery != nil || got.Phones.Sum() != w.all.Sum() {
		t.Error("a replacement that does not hold was taken from the disk")
	}
	for what, old := range map[string]string{
		"the older form": `{"v":1,"product":"stand-in","channel":"stable","serial":99999999999,"phones":["` + w.fresh.Public() + `"]}`,
		"nothing":        "{}", "damaged": "{"} {
		os.WriteFile(s.path(phonesIn), []byte(old), 0o600)
		if got := s.trust(w.c); got.Phones.Sum() != w.first.Sum() {
			t.Error(what)
		}
	}
}

// The older form of the list, where every phone may do everything, is refused everywhere.
func TestTheOlderForm(t *testing.T) {
	w := newLost(t)
	settings := func(phones string) error {
		return second(ParseConfig([]byte(`{"product":"stand-in","name":"x","publisher":"x","update_url":"https://updates.example.com/updates.list","trusted_phones":` + phones + `}`)))
	}
	code(t, "today's form", settings(string(written(w.all))), "ok")
	old := `{"v":1,"product":"stand-in","channel":"stable","serial":1,"phones":["` + w.owner.Public() + `"]}`
	code(t, "the older form in the settings", settings(old), "config_phones")
	code(t, "the older form with an owner", settings(strings.Replace(string(written(w.first)), `"v":2`, `"v":1`, 1)), "config_phones")
	data := strings.Replace(strings.Replace(old, `"serial":1`, `"serial":1799582400`, 1), `,"phones"`, `,"prev":"`+w.all.Sum()+`","phones"`, 1)
	_, err := w.reads(Trust{Phones: w.first}, w.owner, w.at, Link{List: base64.StdEncoding.EncodeToString([]byte(data)), Approval: w.owner.ApprovePhones(w.new, w.at)})
	code(t, "the older form in the chain", err, "chain_broken")
}

// The neutral mark in place of the sign-in name: only the very phone's own.
func TestTheMarkOfAPhone(t *testing.T) {
	w := newApprovals()
	mark := func(p *Phone) string {
		raw, _ := base64.StdEncoding.DecodeString(p.Public())
		sum := sha256.Sum256(raw)
		return hex.EncodeToString(sum[:])
	}
	own := mark(w.phone)
	for user, want := range map[string]string{own: "ok", "admin@example.com": "ok", mark(NewPhone()): "approval_other",
		strings.Repeat("0", 64): "approval_other", "": "approval_other"} {
		code(t, "user "+user, w.read(w.phone.SignBody(w.body(nil), document(map[string]any{"user": user}))), want)
	}
}

// The new phone's own list counts from the end of the phones' 24 hours on, also on a PC that reads both only when all is over: a list
// that it signed on Monday is not taken on Wednesday. The administrator stays on it, so nothing else is wrong with it.
func TestTheNewPhonesListSignedTooEarly(t *testing.T) {
	w := newLost(t)
	h := time.Hour
	monday, wednesday := w.at, w.at.Add(50*h) // Monday 10:00, both have signed; Tuesday 10:00 the new phone begins to count
	signed := func(before Phones, at time.Time) (Phones, Link) {
		p := before.Next(max(at.Unix(), before.Serial+1), w.fresh, w.admin, NewPhone())
		return p, NewLink(p, w.fresh.ApprovePhones(p, at))
	}
	_, hasty := signed(w.new, monday.Add(h))
	proper, good := signed(w.new, monday.Add(waits))
	known, err := w.once(Trust{Phones: w.first}, w.admin, monday, w.step(nil))
	code(t, "read on Monday", err, "ok")
	known = known.passed(wednesday, known.Wait.Boot+50*h)
	final, err := w.once(known, w.fresh, wednesday, w.step(nil))
	code(t, "final on Wednesday", err, "ok")

	// What lies on the disk: as this updater writes it, and as one before it did, without the time.
	stored := func(what string, change func(map[string]any)) Trust {
		s := &Store{Root: t.TempDir()}
		if err := s.keepPhones(w.c, final); err != nil {
			t.Fatal(err)
		}
		var m map[string]any
		if !s.readJSON(phonesIn, &m) {
			t.Fatal("no phones.json")
		}
		change(m)
		if err := s.writeJSON(phonesIn, m); err != nil {
			t.Fatal(err)
		}
		got := s.trust(w.c)
		if got.Phones.Sum() != w.new.Sum() {
			t.Fatalf("%s: other phones are read", what)
		}
		return got
	}
	for what, pc := range map[string]Trust{
		"all in one file":         known,
		"the step was final":      final,
		"after a restart":         stored("after a restart", func(map[string]any) {}),
		"from an older updater":   stored("from an older updater", func(m map[string]any) { delete(m, "since") }),
		"from the package itself": {Phones: w.new},
	} {
		got, err := w.once(pc, w.fresh, wednesday, w.step(nil), hasty)
		code(t, what+": signed on Monday at 11:00", err, "chain_broken")
		if got.now(w.c, wednesday).Sum() != w.new.Sum() {
			t.Errorf("%s: the early list counts", what)
		}
		got, err = w.once(pc, w.fresh, wednesday, w.step(nil), good)
		code(t, what+": signed on Tuesday at 10:00", err, "ok")
		if got.Phones.Sum() != proper.Sum() {
			t.Errorf("%s: the proper list does not count", what)
		}
		// Not behind a proper list either: it is the same phone.
		_, behind := signed(proper, monday.Add(waits-h))
		_, err = w.once(got, w.fresh, wednesday, w.step(nil), good, behind)
		code(t, what+": an early one behind a proper one", err, "chain_broken")
	}

	// While another new phone waits on top of it, and when that one is stopped, the time still holds.
	third := w.new.Next(monday.Add(30*h).Unix(), NewPhone(), w.admin, w.helper)
	again := func(stop *Approval) Link {
		at := monday.Add(30 * h)
		return NewOwner(third, w.admin.ApproveNewOwner(third, at), w.helper.ApproveNewOwner(third, at), stop)
	}
	for what, pc := range map[string]Trust{"all in one file": known, "the step was final": final} {
		got, err := w.once(pc, w.admin, wednesday, w.step(nil), again(nil))
		code(t, what+": another new phone", err, "ok")
		got, err = w.once(got, w.fresh, wednesday, w.step(nil), again(ptr(w.fresh.StopNewOwner(third, monday.Add(31*h)))))
		code(t, what+": and its stop", err, "ok")
		_, err = w.once(got, w.fresh, wednesday, w.step(nil), hasty)
		code(t, what+": and the early list", err, "chain_broken")
	}

	// An older state learns the time from the next file and keeps it.
	s := &Store{Root: t.TempDir()}
	if err := s.writeJSON(phonesIn, Trust{Phones: w.new}); err != nil {
		t.Fatal(err)
	}
	learned, err := w.once(s.trust(w.c), w.fresh, wednesday, w.step(nil))
	code(t, "the next file", err, "ok")
	if err := s.keepPhones(w.c, learned); err != nil {
		t.Fatal(err)
	}
	_, err = w.once(s.trust(w.c), w.fresh, wednesday, hasty) // the server leaves the step out
	code(t, "learned, then without the step", err, "chain_broken")
}

// The phones may name any zone; what this PC keeps is UTC, and the same moment.
func TestTheTimeIsKeptInUTC(t *testing.T) {
	w := newLost(t)
	want := w.at.Add(waits)
	for _, zone := range []int{0, 5*3600 + 30*60, -(9*3600 + 30*60), 5*3600 + 45*60, 23*3600 + 59*60, -(23*3600 + 59*60)} {
		at := w.at.In(time.FixedZone("", zone))
		step := NewOwner(w.new, w.admin.ApproveNewOwner(w.new, at.Add(-time.Hour)), w.helper.ApproveNewOwner(w.new, at), nil)
		got, err := w.reads(Trust{Phones: w.first}, w.fresh, w.at.Add(2*waits), step)
		code(t, at.Format("Z07:00"), err, "ok")
		s := &Store{Root: t.TempDir()}
		if err := s.keepPhones(w.c, got); err != nil {
			t.Fatal(err)
		}
		var m map[string]any
		if !s.readJSON(phonesIn, &m) || m["since"] != want.UTC().Format(time.RFC3339) || !s.trust(w.c).Since.Equal(want) {
			t.Errorf("%s: kept as %v", at.Format("Z07:00"), m["since"])
		}
	}
}

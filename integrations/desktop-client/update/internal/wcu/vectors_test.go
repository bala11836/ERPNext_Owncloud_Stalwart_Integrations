package wcu

import (
	"encoding/json"
	"os"
	"testing"
	"time"
)

// The example files for every reader of the list (CONTRACT.md, section 11).
func TestTheExamplesOfTheList(t *testing.T) {
	data, err := os.ReadFile("testdata/list-roles.json")
	if err != nil {
		t.Fatal(err)
	}
	var all struct {
		Cases []struct {
			Name, Want, Product, Channel string
			Now                          time.Time
			File                         []byte
			ZeroBytes                    int    `json:"zero_bytes"`
			LastSerial                   int64  `json:"last_serial"`
			Known                        Phones `json:"known_phones"`
			KnownNew                     *Link  `json:"known_recovery"`
			WaitedS                      int64  `json:"known_waited_s"` // for how long the reader knows it, by its own count
			After                        string `json:"phones_after"`   // the list that an owner's phone signed
			Counts                       string `json:"counts_after"`   // the one that counts at that moment
		}
	}
	if err := json.Unmarshal(data, &all); err != nil {
		t.Fatal(err)
	}
	seen := map[string]bool{}
	for _, c := range all.Cases {
		file := c.File
		if c.ZeroBytes > 0 {
			file = make([]byte, c.ZeroBytes)
		}
		conf := Config{Product: c.Product, Channel: c.Channel, Phones: c.Known}
		l, trust, err := ReadList(file, conf, Trust{Phones: c.Known, Recovery: c.KnownNew, Wait: Wait{Read: c.Now.Add(-time.Duration(c.WaitedS) * time.Second), Waited: time.Duration(c.WaitedS) * time.Second}}, c.Now)
		if err == nil && l.Serial < c.LastSerial {
			err = Error("list_serial") // as Store.note does
		}
		code(t, c.Name, err, c.Want)
		if trust.Phones.Sum() != c.After || trust.now(conf, c.Now).Sum() != c.Counts {
			t.Errorf("%s: another list of phones is kept", c.Name)
		}
		seen[c.Want] = true
	}
	for _, want := range []string{"ok", "list_too_large", "list_damaged", "list_product", "list_channel", "list_invalid", "list_expired",
		"list_not_yet", "list_serial", "approval_unknown", "approval_other", "approval_damaged", "approval_clock", "chain_broken"} {
		if !seen[want] {
			t.Errorf("no example for %s", want)
		}
	}
}

// A real site's setup file always names two people; the owner alone is for a test site and a trial build.
func TestTheOwnerAloneIsForATestSite(t *testing.T) {
	for channel, alone := range map[string]string{"stable": "config_phones", "early": "config_phones", "test": "ok", "trial": "ok"} {
		for _, c := range []struct {
			phones []*Phone
			want   string
		}{{[]*Phone{NewPhone()}, alone}, {[]*Phone{NewPhone(), nil, NewPhone()}, alone}, {[]*Phone{NewPhone(), NewPhone()}, "ok"}} {
			data, _ := json.Marshal(map[string]any{"product": "stand-in", "name": "x", "publisher": "x", "update_channel": channel,
				"update_url": "https://updates.example.com/updates.list", "trusted_phones": TrustedPhones("stand-in", channel, 1, c.phones...)})
			code(t, channel, second(ParseConfig(data)), c.want)
		}
	}
}

func TestTheThinClientsNameIsTaken(t *testing.T) {
	for product, want := range map[string]string{"thinclient": "config_invalid", "ThinClient": "config_invalid", "thinclient2": "ok"} {
		data, _ := json.Marshal(map[string]any{"product": product, "name": "x", "publisher": "x", "update_url": "https://updates.example.com/updates.list",
			"trusted_phones": TrustedPhones(product, "stable", 1, NewPhone(), NewPhone())})
		code(t, product, second(ParseConfig(data)), want)
	}
}

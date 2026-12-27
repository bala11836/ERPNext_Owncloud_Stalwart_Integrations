package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"flag"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// The app's package.py refuses them too; a release is put together here, with a config.json that package.py may never have seen.
func TestTheExamplesKeysMakeNoRelease(t *testing.T) {
	const app = "../../../app/"
	example, err := os.ReadFile(app + "config.example.json")
	if err != nil {
		t.Fatal(err)
	}
	pair, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	der, _ := x509.MarshalPKIXPublicKey(&pair.PublicKey)
	other := base64.StdEncoding.EncodeToString(der) // one key of the example is enough to be refused
	said := func(channel, owner, admin string) string {
		all := map[string]any{}
		if err := json.Unmarshal(example, &all); err != nil {
			t.Fatal(err)
		}
		phones := all["trusted_phones"].(map[string]any)
		all["update_channel"], phones["channel"] = channel, channel
		if owner != "" {
			phones["owner"] = owner
		}
		if admin != "" {
			phones["admin"] = admin
		}
		data, _ := json.Marshal(all)
		config := filepath.Join(t.TempDir(), "config.json")
		if err := os.WriteFile(config, data, 0o600); err != nil {
			t.Fatal(err)
		}
		err := build(flag.NewFlagSet("build", flag.ContinueOnError), []string{"--app", t.TempDir(), "--pages", app + "pages", "--node", "none", "--node-tags", "x", "--update", "none",
			"--config", config, "--version", "1.2.3", "--out", t.TempDir(), "--engine", app + "electron.lock.json"})
		if err == nil {
			t.Fatal("a build without programs")
		}
		return err.Error()
	}
	for _, channel := range []string{"stable", "early", "tests", "test-2"} {
		for what, keys := range map[string][2]string{"both": {"", ""}, "the owner's": {"", other}, "the administrator's": {other, ""}} {
			if got := said(channel, keys[0], keys[1]); !strings.Contains(got, "example_keys") {
				t.Errorf("%s, %s: %s", channel, what, got)
			}
		}
	}
	if got := said("test", "", ""); strings.Contains(got, "example_keys") || !strings.Contains(got, "wc-node.exe") {
		t.Errorf("a test site may have them: %s", got)
	}
}

func TestSettingsForTheNode(t *testing.T) {
	const method = "https://erp.example.com/api/method/x.y"
	good := []string{"files.example.com:443=100.64.0.1:443", "ERP.example.com:443=100.64.0.1:443"}
	for what, c := range map[string]struct {
		desk, approval string
		hosts          []string
		ok             bool
	}{
		"good":                     {"https://erp.example.com/app", method, good, true},
		"the port written out":     {"https://erp.example.com/app", "https://erp.example.com:443/api/method/x.y", good, true},
		"no desk":                  {"", method, good, false},
		"no approval address":      {"https://erp.example.com/app", "", good, false},
		"only the name":            {"https://erp.example.com/app", "https://erp.example.com", good, false},
		"only the name, and /":     {"https://erp.example.com/app", "https://erp.example.com/", good, false},
		"only the path":            {"https://erp.example.com/app", "/api/method/x.y", good, false},
		"http":                     {"https://erp.example.com/app", "http://erp.example.com/api/method/x.y", good, false},
		"another name":             {"https://erp.example.com/app", "https://sso.example.com/api/method/x.y", good, false},
		"another port":             {"https://erp.example.com/app", "https://erp.example.com:8443/api/method/x.y", good, false},
		"no hosts":                 {"https://erp.example.com/app", method, nil, false},
		"hosts without the Desk":   {"https://erp.example.com/app", method, good[:1], false},
		"the Desk on another port": {"https://erp.example.com/app", method, []string{"erp.example.com:80=100.64.0.1:443"}, false},
	} {
		data, _ := json.Marshal(map[string]any{"desk": c.desk, "approval_url": c.approval, "hosts": c.hosts, "sign_in_site": "https://files.example.com"})
		if err := checkNetwork(data); (err == nil) != c.ok {
			t.Errorf("%s: %v", what, err)
		}
	}
	for site, ok := range map[string]bool{"https://files.example.com": true, "https://FILES.example.com:443/": true, "https://erp.example.com": true, "": false,
		"https://sso.example.com": false, "https://files.example.com:8443": false, "https://files.example.com/x": false, "https://files.example.com/?x": false,
		"http://files.example.com": false, "files.example.com": false} {
		data, _ := json.Marshal(map[string]any{"desk": "https://erp.example.com/app", "approval_url": method, "hosts": good, "sign_in_site": site})
		if err := checkNetwork(data); (err == nil) != ok {
			t.Errorf("sign_in_site %q: %v", site, err)
		}
	}
	sites := []string{"https://erp.example.com", "https://chat.example.com"}
	for _, c := range []struct {
		chat, server string
		ok           bool
	}{
		{"", "", true},
		{"https://chat.example.com", "100.64.0.1:3478", true},
		{"https://CHAT.example.com:443/", "100.127.255.254:1", true},
		{"https://chat.example.com", "", false},
		{"", "100.64.0.1:3478", false},
		{"https://other.example.com", "100.64.0.1:3478", false},
		{"https://chat.example.com:8443", "100.64.0.1:3478", false},
		{"https://chat.example.com/x", "100.64.0.1:3478", false},
		{"http://chat.example.com", "100.64.0.1:3478", false},
		{"https://chat.example.com", "100.64.0.1", false},
		{"https://chat.example.com", "100.64.0.1:0", false},
		{"https://chat.example.com", "100.128.0.1:3478", false},
		{"https://chat.example.com", "192.0.2.1:3478", false},
		{"https://chat.example.com", "calls.example.com:3478", false},
		{"https://chat.example.com", "[fd7a::1]:3478", false},
	} {
		data, _ := json.Marshal(map[string]any{"desk": "https://erp.example.com/app", "approval_url": method, "hosts": good,
			"sign_in_site": "https://files.example.com", "sites": sites, "chat_site": c.chat, "call_server": c.server})
		if err := checkNetwork(data); (err == nil) != c.ok {
			t.Errorf("%+v: %v", c, err)
		}
	}
	if example, err := os.ReadFile("../../../app/config.example.json"); err != nil || checkNetwork(example) != nil {
		t.Error("the example settings are refused")
	}
	if checkNetwork([]byte(`{"hosts":"x"}`)) == nil {
		t.Error("hosts as a text")
	}
}

// A paused PC has lost the ERP, and must still get the fix.
func TestUpdatesDoNotNeedThePrivateNetwork(t *testing.T) {
	for address, ok := range map[string]bool{
		"https://updates.example.com/wc/updates.list": true, "https://localhost:18443/updates.list": true, "https://8.8.8.8/updates.list": true,
		"https://notfiles.example.com/updates.list": true,
		"https://erp.example.com/updates.list":      false, "https://FILES.example.com:8443/updates.list": false, "https://files.example.com./updates.list": false,
		"https://100.64.0.1/updates.list": false, "https://100.127.0.9:8443/updates.list": false, "https://10.0.0.1/updates.list": false,
		"https://192.168.1.1/updates.list": false, "https://127.0.0.1/updates.list": false, "https://[fd7a::1]/updates.list": false,
		"https://[::ffff:100.64.0.1]/updates.list": false,
	} {
		data, _ := json.Marshal(map[string]any{"desk": "https://erp.example.com/app", "approval_url": "https://erp.example.com/api/method/x.y",
			"hosts": []string{"files.example.com:443=100.64.0.1:443", "ERP.example.com:443=100.64.0.1:443"}, "sign_in_site": "https://files.example.com", "update_url": address})
		if err := checkNetwork(data); (err == nil) != ok {
			t.Errorf("%s: %v", address, err)
		}
	}
}

func TestTheNodeIsBuiltAsItsReadmeSays(t *testing.T) {
	for what, c := range map[string]struct {
		tags, flags string
		ok          bool
	}{
		"good":        {"two,one", "-s -w -H windowsgui", true},
		"a tag less":  {"one", "-s -w -H windowsgui", false},
		"a tag more":  {"one,two,three", "-s -w -H windowsgui", false},
		"no tags":     {"", "-s -w -H windowsgui", false},
		"has console": {"one,two", "-s -w", false},
	} {
		exe := filepath.Join(t.TempDir(), "wc-node.exe")
		if out, err := exec.Command("go", "build", "-p", "2", "-trimpath", "-tags", c.tags, "-ldflags", c.flags, "-o", exe, "../standin").CombinedOutput(); err != nil {
			t.Fatalf("%v %s", err, out)
		}
		if err := checkNode(exe, "one,two\n"); (err == nil) != c.ok {
			t.Errorf("%s: %v", what, err)
		}
		if checkNode(exe, "") == nil {
			t.Errorf("%s: no tags asked for", what)
		}
	}
	if checkNode("rules.go", "one") == nil {
		t.Error("not a program")
	}
}

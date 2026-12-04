package main

import (
	"bytes"
	"encoding/json"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

// search hands over the facts that fit (#407): one fact the query names comes alone, -min-score 0 hands over every
// fact up to -n as before, and a query nothing fits says so instead of printing nothing.
func TestSearchHandsOverWhatFits(t *testing.T) {
	env(t)
	nats := addFactForTest(t, "-origin", "x 2026-10-25", "Брокер nats на db1 слушает порт 4222, мониторинг nats на 8222, кластер nats из трёх узлов.")
	for _, c := range []string{"Порт postgres на db1 — 5432.", "На db1 стоит node_exporter.", "db1 перезагружали в среду."} {
		addFactForTest(t, "-origin", "x 2026-10-25", c)
	}
	count := func(args ...string) []string {
		t.Helper()
		var out bytes.Buffer
		if err := runSearch(append([]string{"-json"}, args...), &out); err != nil {
			t.Fatal(err)
		}
		var facts []struct{ ID string }
		if err := unmarshalFacts(out.Bytes(), &facts); err != nil {
			t.Fatal(err)
		}
		var ids []string
		for _, f := range facts {
			ids = append(ids, f.ID)
		}
		return ids
	}
	if got := count("брокер nats db1"); len(got) != 1 || got[0] != nats {
		t.Errorf("default: %q, want the nats fact alone", got)
	}
	if got := count("-min-score", "0", "брокер nats db1"); len(got) != 4 {
		t.Errorf("-min-score 0: %d facts, want all four", len(got))
	}
	var out bytes.Buffer
	if err := runSearch([]string{"kubernetes"}, &out); err != nil {
		t.Fatal(err)
	}
	if strings.TrimSpace(out.String()) != "No stored facts match." {
		t.Errorf("a query nothing fits printed %q", out.String())
	}
}

// The flags of #409 reach the search: outside a repository the default is the whole base, -kind and -in narrow it,
// -all-words requires each word, and a wrong value fails before the base is opened.
func TestSearchFlags(t *testing.T) {
	env(t)
	rule := addFactForTest(t, "-origin", "x 2026-10-25", "-kind", "rule", "-scope", "global", "nats держим на 4222.")
	pit := addFactForTest(t, "-origin", "x 2026-10-25", "-kind", "pitfall", "-scope", "repo:example.com/them/lib",
		"nats на db1 падает без памяти.")
	ids := func(args ...string) []string {
		t.Helper()
		var out bytes.Buffer
		if err := runSearch(append([]string{"-json"}, args...), &out); err != nil {
			t.Fatal(err)
		}
		var facts []struct{ ID string }
		if err := unmarshalFacts(out.Bytes(), &facts); err != nil {
			t.Fatal(err)
		}
		var ids []string
		for _, f := range facts {
			ids = append(ids, f.ID)
		}
		return ids
	}
	if got := ids("-min-score", "0", "nats"); len(got) != 2 {
		t.Errorf("default outside a repository: %q, want both facts", got)
	}
	if got := ids("-min-score", "0", "-in", "repo:example.com/them/lib", "nats"); len(got) != 1 || got[0] != pit {
		t.Errorf("-in repo:KEY: %q, want the pitfall", got)
	}
	if got := ids("-min-score", "0", "-in", "global", "nats"); len(got) != 1 || got[0] != rule {
		t.Errorf("-in global: %q, want the rule", got)
	}
	if got := ids("-min-score", "0", "-in", "all", "-kind", "pitfall", "nats"); len(got) != 1 || got[0] != pit {
		t.Errorf("-in all -kind pitfall: %q, want the pitfall", got)
	}
	if got := ids("-in", "all", "-all-words", "nats db1"); len(got) != 1 || got[0] != pit {
		t.Errorf("-all-words: %q, want the fact with both words", got)
	}
	for _, bad := range [][]string{{"-in", "everywhere"}, {"-kind", "wish"}, {"-since", "yesterday"}} {
		if err := runSearch(append(bad, "nats"), &bytes.Buffer{}); err == nil {
			t.Errorf("%q: want an error", bad)
		}
	}
}

// Flags after the text steer the search as they do before it (#481): agents write `search "words" -in all`, and the
// flags used to become words of the query. After "--" a dash is a word; an unknown flag still fails.
func TestSearchFlagsAfterTheText(t *testing.T) {
	env(t)
	addFactForTest(t, "-origin", "x 2026-10-25", "-kind", "rule", "-scope", "global", "nats держим на 4222.")
	pit := addFactForTest(t, "-origin", "x 2026-10-25", "-kind", "pitfall", "-scope", "repo:example.com/them/lib",
		"nats на db1 падает без памяти.")
	addFactForTest(t, "-origin", "x 2026-10-25", "-scope", "global", "Флаг -kind выбирает вид факта.")
	search := func(args ...string) []string {
		t.Helper()
		var out bytes.Buffer
		if err := runSearch(args, &out); err != nil {
			t.Fatal(err)
		}
		var facts []struct{ ID string }
		if err := unmarshalFacts(out.Bytes(), &facts); err != nil {
			t.Fatal(err)
		}
		var ids []string
		for _, f := range facts {
			ids = append(ids, f.ID)
		}
		return ids
	}
	before := search("-json", "-min-score", "0", "-in", "all", "-kind", "pitfall", "-n", "1", "nats")
	after := search("nats", "-in", "all", "-kind=pitfall", "-n", "1", "-json", "-min-score", "0")
	if len(before) != 1 || before[0] != pit || strings.Join(after, ",") != strings.Join(before, ",") {
		t.Errorf("flags after the text: %q, before it: %q, want the pitfall alone in both", after, before)
	}
	if got := search("-json", "-in", "global", "--", "-kind", "выбирает"); len(got) != 1 {
		t.Errorf(`"--" then "-kind выбирает": %q, want the fact that holds the words`, got)
	}
	if err := runSearch([]string{"nats", "-everywhere"}, &bytes.Buffer{}); err == nil {
		t.Error("an unknown flag after the text: want an error")
	}
}

// A query in Chinese, Japanese or Korean gets the hint to search in the facts' languages, with facts or without
// (#410); a Russian or English query does not.
func TestSearchHintsOnCJK(t *testing.T) {
	env(t)
	addFactForTest(t, "-origin", "x 2026-10-25", "Headscale на сервере обновляют через docker compose pull.")
	run := func(query string) string {
		t.Helper()
		var out bytes.Buffer
		if err := runSearch([]string{query}, &out); err != nil {
			t.Fatal(err)
		}
		return out.String()
	}
	if got := run("如何更新 headscale"); !strings.Contains(got, "Headscale на сервере") || !strings.Contains(got, cjkHint) {
		t.Errorf("CJK query with a hit: %q", got)
	}
	if got := run("如何更新"); !strings.Contains(got, "No stored facts match.") || !strings.Contains(got, cjkHint) {
		t.Errorf("CJK query without a hit: %q", got)
	}
	if got := run("headscale обновить"); strings.Contains(got, cjkHint) {
		t.Errorf("a Russian query got the hint: %q", got)
	}
}

// In a repository, search finds the repository's, this host's and the global facts without -in, and an answer with
// none of them searches every repository and says so ahead of the facts (#418, #712).
func TestSearchDefaultInARepository(t *testing.T) {
	dir := env(t)
	repo := filepath.Join(dir, "shop")
	key := gitRepo(t, repo)
	t.Chdir(repo)
	own := addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "repo:"+key, "nats магазина слушает 4222.")
	host := addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "host:"+currentHost(), "nats на этом хосте в docker.")
	global := addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "global", "nats держим на 4222 везде.")
	lib := addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "repo:example.com/them/lib", "nats библиотеки на 4223.")
	var out bytes.Buffer
	if err := runSearch([]string{"-min-score", "0", "nats"}, &out); err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{own, host, global} {
		if !strings.Contains(out.String(), id) {
			t.Errorf("default search lacks %s: %q", id, out.String())
		}
	}
	if strings.Contains(out.String(), "библиотеки") || strings.Contains(out.String(), widenedHint) {
		t.Errorf("a default search with facts of its own widened: %q", out.String())
	}

	out.Reset()
	if err := runSearch([]string{"библиотеки"}, &out); err != nil {
		t.Fatal(err)
	}
	lines := strings.Split(strings.TrimSpace(out.String()), "\n")
	if len(lines) != 2 || lines[0] != widenedHint || !strings.HasPrefix(lines[1], lib+" ") {
		t.Errorf("an empty default search printed %q, want the widening line, then the library's fact", out.String())
	}

	out.Reset()
	if err := runSearch([]string{"-json", "библиотеки"}, &out); err != nil {
		t.Fatal(err)
	}
	var answer searchAnswer
	if err := json.Unmarshal(out.Bytes(), &answer); err != nil {
		t.Fatal(err)
	}
	if !answer.Widened || len(answer.Facts) != 1 || answer.Facts[0].ID != lib || !slices.Contains(answer.Hints, widenedHint) {
		t.Errorf("-json of a widened search = %+v", answer)
	}

	out.Reset()
	if err := runSearch([]string{"-json", "nats"}, &out); err != nil {
		t.Fatal(err)
	}
	if strings.Contains(out.String(), `"widened"`) {
		t.Errorf("-json of a search with facts of its own carries widened: %s", out.String())
	}

	out.Reset()
	if err := runSearch([]string{"5672"}, &out); err != nil {
		t.Fatal(err)
	}
	if got := strings.TrimSpace(out.String()); got != "No stored facts match." {
		t.Errorf("a search no repository answers printed %q", got)
	}
}

func TestSearchDefaultExcludesForeignHosts(t *testing.T) {
	dir := env(t)
	t.Setenv("MEMCUE_HOST", "test-mac")
	repo := filepath.Join(dir, "shop")
	key := gitRepo(t, repo)

	own := addFactForTest(t, "-scope", "host:test-mac", "Nats daemon uses the capybara profile.")
	foreignGlobal := addFactForTest(t, "-origin", "_global 2026-10-25", "-scope", "host:other",
		"Nats daemon uses the badger profile.")
	foreignProject := addFactForTest(t, "-origin", key+" 2026-10-25", "-scope", "host:other",
		"Nats daemon uses the wolverine profile.")
	otherRepo := addFactForTest(t, "-origin", "example.com/them/lib 2026-10-25", "-scope", "repo:example.com/them/lib",
		"Nats daemon uses the lynx profile.")
	foreignOnly := addFactForTest(t, "-origin", "example.com/them/lib 2026-10-25", "-scope", "host:other",
		"Redis daemon uses the heron profile.")

	for _, tc := range []struct {
		name    string
		cwd     string
		in      string
		query   string
		want    []string
		widened bool
	}{
		{"default narrows", repo, "", "nats", []string{own}, false},
		{"default widens", repo, "", "lynx badger wolverine", []string{otherRepo}, true},
		{"default finds no eligible fact", repo, "", "heron", nil, false},
		{"outside Git", dir, "", "nats", []string{own, otherRepo}, false},
		{"named host", repo, "host:other", "redis", []string{foreignOnly}, false},
		{"explicit all", repo, "all", "nats", []string{own, foreignGlobal, foreignProject, otherRepo}, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var out bytes.Buffer
			if err := runSearch([]string{"-json", "-min-score", "0", "-cwd", tc.cwd, "-in", tc.in, tc.query}, &out); err != nil {
				t.Fatal(err)
			}
			var answer searchAnswer
			if err := json.Unmarshal(out.Bytes(), &answer); err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, fact := range answer.Facts {
				ids = append(ids, fact.ID)
			}
			slices.Sort(ids)
			slices.Sort(tc.want)
			if !slices.Equal(ids, tc.want) || answer.Widened != tc.widened {
				t.Errorf("got %v with widened=%v, want %v with widened=%v; answer: %s",
					ids, answer.Widened, tc.want, tc.widened, out.String())
			}
		})
	}
}

// An explicit place is kept as given: an empty -in host answer is not widened (#712).
func TestSearchExplicitPlaceIsNotWidened(t *testing.T) {
	dir := env(t)
	repo := filepath.Join(dir, "shop")
	gitRepo(t, repo)
	t.Chdir(repo)
	addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "repo:example.com/them/lib", "nats библиотеки на 4223.")
	var out bytes.Buffer
	if err := runSearch([]string{"-in", "host", "библиотеки"}, &out); err != nil {
		t.Fatal(err)
	}
	if got := strings.TrimSpace(out.String()); got != "No stored facts match." {
		t.Errorf("-in host printed %q, want no facts", got)
	}
}

// -in project is gone (#712): alone or in a union it fails and points to the default and to -in repo:KEY.
func TestSearchRejectsProject(t *testing.T) {
	env(t)
	for _, in := range []string{"project", "host, project"} {
		err := runSearch([]string{"-in", in, "nats"}, &bytes.Buffer{})
		if err == nil || err.Error() != errProjectGone {
			t.Errorf("-in %q: got %v, want %q", in, err, errProjectGone)
		}
	}
}

// -in repo:KEY takes the end of a stored key, and a key nothing ends with fails with the stored keys named (#418).
func TestSearchResolvesARepositorySuffix(t *testing.T) {
	env(t)
	lib := addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "repo:example.com/them/lib", "nats библиотеки на 4223.")
	addFactForTest(t, "-origin", "x 2026-10-26", "-scope", "repo:example.com/them/app", "nats приложения на 4224.")
	var out bytes.Buffer
	if err := runSearch([]string{"-in", "repo:lib", "nats"}, &out); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), lib) || strings.Contains(out.String(), "приложения") {
		t.Errorf("-in repo:lib printed %q, want the library's fact alone", out.String())
	}
	err := runSearch([]string{"-in", "repo:libs", "nats"}, &bytes.Buffer{})
	want := `-in repo:libs: no stored repository key ends with "libs"; known keys: example.com/them/app, example.com/them/lib`
	if err == nil || err.Error() != want {
		t.Errorf("got %v, want %q", err, want)
	}
}

// -in repo:KEY finds the facts learnt in the origin tier KEY although no fact carries the scope repo:KEY: the filter
// matches origins too, and the key check must not refuse what the filter would find (#459).
func TestSearchRepoKeyIsAnOriginTier(t *testing.T) {
	env(t)
	notes := addFactForTest(t, "-origin", "widget-notes 2026-10-01", "-scope", "repo:example.com/team/widget",
		"Widget deploy runs from the release branch.")
	var out bytes.Buffer
	if err := runSearch([]string{"-in", "repo:widget-notes", "deploy"}, &out); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), notes) {
		t.Errorf("-in repo:widget-notes printed %q, want the fact learnt there", out.String())
	}
}

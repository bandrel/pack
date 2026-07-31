"""Regression tests for silent-failure bugs in PACK.

Each test names the behaviour it protects. Run with: python3 -m pytest tests/ -v
"""

import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import maskgen  # noqa: E402
import policygen  # noqa: E402
import statsgen  # noqa: E402


def write_masks(tmp_path, rows, name="pw.masks"):
    """Write a statsgen-style masks CSV and return its path."""
    path = tmp_path / name
    path.write_text("".join("%s,%d\n" % (m, c) for m, c in rows))
    return str(path)


# ---------------------------------------------------------------------------
# maskgen: filter direction
# ---------------------------------------------------------------------------

FAST = "?d?d?d?d"          # 10^4        = 10,000
SLOW = "?l?l?l?l?l?l?l?l"  # 26^8 ~= 2.1e11 -> ~208s at 1e9 pps


def test_mintime_keeps_only_slow_masks(tmp_path):
    """--mintime is a lower bound: masks faster than it must be dropped."""
    mg = maskgen.MaskGen()
    mg.mintime = 100
    mg.loadmasks(write_masks(tmp_path, [(FAST, 1), (SLOW, 1)]))
    assert SLOW in mg.masks
    assert FAST not in mg.masks


def test_maxtime_keeps_only_fast_masks(tmp_path):
    """--maxtime is an upper bound."""
    mg = maskgen.MaskGen()
    mg.maxtime = 100
    mg.loadmasks(write_masks(tmp_path, [(FAST, 1), (SLOW, 1)]))
    assert FAST in mg.masks
    assert SLOW not in mg.masks


def test_mincomplexity_keeps_only_complex_masks(tmp_path):
    """--mincomplexity is a lower bound."""
    mg = maskgen.MaskGen()
    mg.mincomplexity = 1000000
    mg.loadmasks(write_masks(tmp_path, [(FAST, 1), (SLOW, 1)]))
    assert SLOW in mg.masks
    assert FAST not in mg.masks


def test_maxcomplexity_keeps_only_simple_masks(tmp_path):
    """--maxcomplexity is an upper bound."""
    mg = maskgen.MaskGen()
    mg.maxcomplexity = 1000000
    mg.loadmasks(write_masks(tmp_path, [(FAST, 1), (SLOW, 1)]))
    assert FAST in mg.masks
    assert SLOW not in mg.masks


# ---------------------------------------------------------------------------
# maskgen: occurrence accounting
# ---------------------------------------------------------------------------

def test_duplicate_masks_across_files_aggregate(tmp_path):
    """A mask seen in two input files must sum its occurrences, so that
    coverage of the full input reports 100% rather than a fraction."""
    a = write_masks(tmp_path, [(FAST, 3), (SLOW, 2)], "a.masks")
    b = write_masks(tmp_path, [(FAST, 5), (SLOW, 1)], "b.masks")
    mg = maskgen.MaskGen()
    mg.loadmasks(a)
    mg.loadmasks(b)
    assert mg.total_occurrence == 11
    assert sum(m["occurrence"] for m in mg.masks.values()) == mg.total_occurrence
    assert mg.masks[FAST]["occurrence"] == 8
    assert mg.masks[SLOW]["occurrence"] == 3


def test_empty_masks_file_does_not_crash(tmp_path, capsys):
    """An input file with no usable masks must not divide by zero."""
    mg = maskgen.MaskGen()
    mg.loadmasks(write_masks(tmp_path, []))
    mg.generate_masks("optindex")
    assert "Masks generated: 0" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# maskgen: complexity of unrecognised masks
# ---------------------------------------------------------------------------

def test_mask_with_literal_characters_is_rejected(tmp_path):
    """A mask containing literals (not pure ?x tokens) has no computable
    complexity, so it must be skipped rather than silently under-counted."""
    mg = maskgen.MaskGen()
    mg.loadmasks(write_masks(tmp_path, [("?u?l?lpass", 1), (SLOW, 1)]))
    assert "?u?l?lpass" not in mg.masks
    assert SLOW in mg.masks


def test_custom_charset_without_length_is_rejected(tmp_path):
    """?1 with no --custom-charset1-len cannot be costed, so skip it."""
    mg = maskgen.MaskGen()
    mg.loadmasks(write_masks(tmp_path, [("?1?1?1?1", 1), (SLOW, 1)]))
    assert "?1?1?1?1" not in mg.masks
    assert SLOW in mg.masks


def test_custom_charset_with_length_is_costed(tmp_path):
    mg = maskgen.MaskGen()
    mg.customcharset1len = 10
    mg.loadmasks(write_masks(tmp_path, [("?1?1?1?1", 1)]))
    assert mg.masks["?1?1?1?1"]["complexity_raw"] == 10 ** 4


def test_getcomplexity_returns_none_for_unknown_token():
    assert maskgen.MaskGen().getcomplexity("?u?l?lpass") is None
    assert maskgen.MaskGen().getcomplexity("?d?d") == 100


# ---------------------------------------------------------------------------
# maskgen / policygen: runtime precision
# ---------------------------------------------------------------------------

def test_subsecond_mask_time_is_not_zero(tmp_path):
    """At 1e9 pps a 4-digit mask takes 10 microseconds, not 0 seconds.
    Truncating to 0 makes --targettime and the time filters meaningless."""
    mg = maskgen.MaskGen()
    mg.loadmasks(write_masks(tmp_path, [(FAST, 1)]))
    assert mg.masks[FAST]["time"] > 0
    assert mg.masks[FAST]["time"] == pytest.approx(10000 / 1e9)


def test_target_time_is_not_exceeded(tmp_path, capsys):
    """Masks emitted must fit inside --targettime; the mask that would
    overshoot has to be withheld, not written and then noticed."""
    out = tmp_path / "out.hcmask"
    mg = maskgen.MaskGen()
    mg.target_time = 300  # room for SLOW (~208s) but not two of them
    mg.output_file = open(str(out), "w")
    mg.loadmasks(write_masks(tmp_path, [("?l?l?l?l?l?l?l?l", 5), ("?u?u?u?u?u?u?u?u", 4)]))
    mg.generate_masks("occurrence")
    mg.output_file.close()
    capsys.readouterr()
    written = [m for m in out.read_text().split("\n") if m]
    total = sum(mg.getcomplexity(m) / mg.pps for m in written)
    assert total <= mg.target_time


def test_policygen_reports_subsecond_totals(capsys):
    pg = policygen.PolicyGen()
    pg.minlength = pg.maxlength = 3
    pg.generate_masks(False)
    out = capsys.readouterr().out
    assert "Total Masks:  64" in out
    assert "Time: 0:00:00\n" not in out  # 64 3-char masks are ~ms, not 0


# ---------------------------------------------------------------------------
# statsgen
# ---------------------------------------------------------------------------

def make_passwords(tmp_path, passwords):
    path = tmp_path / "pw.txt"
    path.write_text("\n".join(passwords) + "\n")
    return str(path)


def test_advanced_masks_shown_unless_hiderare(tmp_path, capsys):
    """Without --hiderare every advanced mask must be listed. 200 distinct
    passwords each hold 0.5% of the sample, which integer-truncates to 0%."""
    passwords = ["pass%03d" % i for i in range(200)] + ["Zz9!aaaa"]
    sg = statsgen.StatsGen()
    sg.generate_stats(make_passwords(tmp_path, passwords))
    sg.print_stats()
    out = capsys.readouterr().out
    assert "?u?l?d?s?l?l?l?l" in out


def test_advanced_masks_hidden_with_hiderare(tmp_path, capsys):
    passwords = ["pass%03d" % i for i in range(200)] + ["Zz9!aaaa"]
    sg = statsgen.StatsGen()
    sg.hiderare = True
    sg.generate_stats(make_passwords(tmp_path, passwords))
    sg.print_stats()
    assert "?u?l?d?s?l?l?l?l" not in capsys.readouterr().out


def test_empty_password_file_does_not_crash(tmp_path, capsys):
    sg = statsgen.StatsGen()
    sg.generate_stats(make_passwords(tmp_path, []))
    sg.print_stats()
    # Must report that there is nothing to analyze rather than dividing by zero.
    assert "No passwords" in capsys.readouterr().out


def test_all_passwords_filtered_out_does_not_crash(tmp_path, capsys):
    sg = statsgen.StatsGen()
    sg.minlength = 99
    sg.generate_stats(make_passwords(tmp_path, ["abc", "def"]))
    sg.print_stats()
    assert "(0/2)" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# rulegen (enchant is stubbed so these run without the native library)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rulegen_mod():
    if "enchant" not in sys.modules:
        stub = types.ModuleType("enchant")

        class _Dict:
            def __init__(self, *a, **k):
                self.provider = types.SimpleNamespace(name="stub")

            def check(self, word):
                return False

            def suggest(self, word):
                return []

        class _Broker:
            def set_ordering(self, *a):
                pass

        stub.Broker = _Broker
        stub.Dict = lambda *a, **k: _Dict()
        stub.request_pwl_dict = lambda *a, **k: _Dict()
        sys.modules["enchant"] = stub
    import rulegen
    return rulegen


class FakeQueue:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)


def test_word_with_no_rules_does_not_crash(rulegen_mod):
    """generate_hashcat_rules returns [] when nothing survives max_rule_len.
    Indexing [0] on that killed the worker process silently."""
    rg = rulegen_mod.RuleGen()
    words = [{"suggestion": "password", "hashcat_rules": [], "pre_rule": []}]
    rules_q, words_q = FakeQueue(), FakeQueue()
    rg.print_hashcat_rules(words, "password123", rules_q, words_q)
    assert rules_q.items == []


def test_word_with_rules_still_emitted_alongside_empty_one(rulegen_mod):
    rg = rulegen_mod.RuleGen()
    words = [
        {"suggestion": "empty", "hashcat_rules": [], "pre_rule": []},
        {"suggestion": "password", "hashcat_rules": [["$1"]], "pre_rule": []},
    ]
    rules_q, words_q = FakeQueue(), FakeQueue()
    rg.print_hashcat_rules(words, "password1", rules_q, words_q)
    assert rules_q.items == ["$1"]
    assert "password" in words_q.items
    assert "empty" not in words_q.items


def test_max_rules_caps_rules_per_word(rulegen_mod):
    """--maxrules promises a cap on rules considered per source word."""
    rg = rulegen_mod.RuleGen()
    rg.more_rules = True
    rg.max_rules = 1
    rules = rg.generate_hashcat_rules("password", "Pa55word!")
    assert len(rules) <= 1


def test_top10_percentages_use_their_own_total(rulegen_mod, tmp_path):
    """Word percentages must be relative to the word count, not the rule
    count; mixing them made the reported shares meaningless."""
    from collections import Counter
    rg = rulegen_mod.RuleGen()
    counter = Counter({"alpha\n": 3, "beta\n": 1})
    sorted_path = tmp_path / "out.word"
    with open(str(sorted_path), "w") as f:
        lines = rg.print_top10(counter, f)
    assert lines[0] == ("alpha", 3, 75.0)
    assert lines[1] == ("beta", 1, 25.0)
    assert sorted_path.read_text() == "alpha\nbeta\n"


def test_rulegen_survives_pickling(rulegen_mod):
    """multiprocessing uses 'spawn' on macOS and Windows, which pickles the
    RuleGen instance to reach each worker. The lambda rule table and the native
    Enchant handle cannot be pickled, so they must be rebuilt in the child --
    otherwise no worker starts at all."""
    # Round-trips an object built in this process, which is what spawn does;
    # no external or untrusted pickle data is involved.
    import pickle
    rg = rulegen_mod.RuleGen()
    clone = pickle.loads(pickle.dumps(rg))
    assert clone.hashcat_rule[':']("abc") == "abc"
    assert clone.hashcat_rule["u"]("abc") == "ABC"
    assert clone.enchant is not None
    assert clone.max_rule_len == rg.max_rule_len


def test_truncate_and_extract_rules_are_distinct(rulegen_mod):
    """The extract rule belongs under "x"; keying it "'" silently replaced
    truncate and left "x" missing from the table."""
    rg = rulegen_mod.RuleGen()
    assert rg.hashcat_rule["'"]("password", 4) == "pass"
    assert rg.hashcat_rule["x"]("password", 2, 3) == "ssw"
    assert rg.hashcat_rule["O"]("password", 2, 3) == "paord"


def test_hashcat_offsets_beyond_z_are_rejected(rulegen_mod):
    """Hashcat positions are 0-9A-Z; past that the old code emitted '[' and
    friends, producing rules that silently do the wrong thing."""
    rg = rulegen_mod.RuleGen()
    assert rg.int_to_hashcat(9) == "9"
    assert rg.int_to_hashcat(10) == "A"
    assert rg.int_to_hashcat(35) == "Z"
    with pytest.raises(ValueError):
        rg.int_to_hashcat(36)

# Changelog

## Unreleased

This fork picks up maintenance of PACK. It is based on
[briangillan/pack](https://github.com/briangillan/pack), whose modernization
pass (argparse, PEP 8, `with`-based file handling) sits on top of the Python 3
port in [Hydraze/pack](https://github.com/Hydraze/pack), itself a port of
[iphelix/pack](https://github.com/iphelix/pack).

That base already corrected the inverted `maskgen` filter comparisons, the
missing `?b`/`?h`/`?H`/`?1`-`?4` charsets, the Top-10-words denominator and the
`'`/`x` rule-key collision. What follows is what remained, all of it bugs that
produced wrong output or silently did nothing without reporting an error.

### rulegen no longer fails to start on macOS and Windows

Since Python 3.8, `multiprocessing` defaults to the `spawn` start method on
those platforms, which pickles the `RuleGen` instance to reach each worker. The
instance held a dict of lambdas (the hashcat rule engine) and a native Enchant
handle, neither of which can be pickled, so every worker died with a
`PicklingError` before any analysis ran. The rule engine is now rebuilt in the
child process instead of being sent to it.

### Ctrl-C now ends a run

`rulegen` documents Ctrl-C as the way to stop early and still generate
statistics. A single SIGINT did not stop the read loop; runs continued to the
end of the input. SIGINT is now a request to stop reading, and shutdown stops
the analysis workers before the output writers so the tail of the analysis is
not lost.

### Uncostable masks were admitted with an understated cost

An unrecognised mask token (a literal in a `.hcmask`, or `?1` with no declared
length) printed a warning but left the complexity multiplier untouched, so the
mask stayed in the run costed as 1. Such masks are now rejected.

### Occurrence accounting across multiple mask files

A mask appearing in more than one input file was overwritten rather than
accumulated, while the coverage denominator counted every occurrence. A complete
mask set could report a fraction of its true coverage.

### Runtime estimates truncated to zero

Mask runtimes used integer division, so anything under one second became `0s`.
At the default 1e9 keys/sec that is every mask below a billion candidates,
which defeated `--targettime` and the time filters. `--targettime` also now
withholds the mask that would overshoot instead of emitting it and then
reporting the overshoot.

### Reporting fixes

- `statsgen`: the Advanced Masks section ignored `--hiderare` and always hid
  entries under 1%. It is now gated like every other section; the output file
  still receives the full set.
- `rulegen`: the progress line reported the previous segment's start offset
  rather than elapsed time.
- Empty or fully filtered input no longer divides by zero in any of the tools.

### Options that did nothing

- `rulegen --maxrules` was never read; it is now enforced.
- `rulegen --hashcat` never ran a verification; it now does, and says so plainly
  when the hashcat binary is not where it expects.
- `maskgen` zero-valued filters were discarded as falsey; `--pps 0` is now
  rejected instead of dividing by zero.

### Rule engine correctness

- A source word with no surviving rules crashed the worker process on an
  empty-list index, silently reducing parallelism.
- Hashcat positions past `Z` emitted stray punctuation; they now raise.

### Tests

Adds `tests/test_pack.py`, covering each of the above. Run with:

    python3 -m pytest tests/

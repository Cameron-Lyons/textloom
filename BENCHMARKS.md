# Performance measurements

Measured locally on October 7 to 9, 2026 with Rust 1.99.0, Cargo's default release
profile, Linux x86_64, and an Intel Core Ultra 5 325. These are elapsed-time averages from
the standalone harnesses, not statistical confidence intervals. CPU frequency,
background work, fonts, accessibility activation, and document contents affect
results. The rendering table reports the median of three runs; each run averages
repeated operations. CI runs these harnesses as smoke tests without timing thresholds.

```sh
cargo bench --locked --bench editing
cargo bench --locked --features egui --bench rendering
```

Setting `TEXTLOOM_BENCH_QUICK=1` divides every timed loop's iteration count by
10, keeping at least two iterations, so smoke runs finish quickly;
`scripts/check-release.sh` and CI use it. Recorded results come from full runs
without it. Sections below are tied to the runs they describe; later changes are
summarized in [Changes since the recorded runs](#changes-since-the-recorded-runs).

## egui frames

The same `benches/rendering.rs` harness was run against baseline commit
`2ac6269dacf515648fb8cc66f2d315b94d193115` and updated source commit
`ff211806c4400ba26b090b1d7e50c343c739cd4d`. For
the baseline, copy this new harness into that checkout and declare its
`harness = false` / `required-features = ["egui"]` Cargo benchmark target.

Both sources were compiled in separate Cargo target directories, then run
sequentially with the same toolchain, release profile, lockfile dependencies,
features, and harness. Use distinct target directories for each checkout to
prevent Cargo from reusing identically named artifacts across revisions:

```sh
CARGO_TARGET_DIR=/tmp/textloom-bench-baseline cargo bench --manifest-path /path/to/baseline/Cargo.toml --locked --features egui --bench rendering
CARGO_TARGET_DIR=/tmp/textloom-bench-current cargo bench --manifest-path /path/to/current/Cargo.toml --locked --features egui --bench rendering
```

The workload uses 100 or 10,000 unique populated Unicode paragraphs plus one
trailing empty paragraph, an 800×600 headless egui viewport inside a vertical
`ScrollArea`, and three warmup frames. Accessibility is inactive and the widget
is unfocused. The 100-paragraph case averages 1,000 idle frames; the 10,000 case
averages 100. Each edit iteration inserts one character in the middle paragraph,
renders, undoes, and renders again; the reported value divides the whole
iteration by two. Shape tessellation and submission to a native GPU are not measured.

| Populated paragraphs | Operation | Before (µs) | After (µs) |
| ---: | --- | ---: | ---: |
| 100 | Idle frame | 26.32 | 9.39 |
| 100 | Local edit + frame | 45.81 | 26.96 |
| 10,000 | Idle frame | 1,909.14 | 9.40 |
| 10,000 | Local edit + frame | 2,882.31 | 244.33 |

The 10,000-paragraph sample is about 203× faster while idle and 12× faster for
local edits. The three isolated runs ranged from 9.05 to 10.19 µs idle and
239.71 to 247.31 µs per edit/frame. The widget retains paragraph galleys and geometry,
checks an immutable content token, detects egui font-cache resets through a
small cached galley, and paints only visible paragraphs. An edit still checks
paragraph identities and rebuilds geometry across the document; initial layout
and font/DPI/appearance changes still lay out every paragraph.

## Unicode navigation

The fixed phrase `café 👩‍💻 नमस्ते 🇺🇸 ` repeats 10,000 times: 460,000 UTF-8
bytes. The caret starts 90% through the paragraph. Vertical movement uses two
identical paragraphs. The baseline scanned Unicode text on every operation.
The updated harness reports first-use index construction separately from
repeated queries (2,000 validation/word iterations and 1,000 vertical pairs).

| Operation | Before average (µs) | After cold (µs) | After warm (µs) |
| --- | ---: | ---: | ---: |
| Validate caret | 2,645.18 | 3,404.36 | 0.02 |
| Word backward + forward | 10,382.12 | 3,733.81 | 0.15 |
| Paragraph down + up | 5,573.70 | 3,548.68 | 0.01 |

Word timing warms grapheme validation before measuring the first word query;
vertical timing warms the starting paragraph first. First-use caches allocate
and scan the required text, so a single cold validation can cost more than the
old scan. Warm queries use indexed boundaries. Grapheme, scalar, and word
indexes are independently lazy and shared through formatting/history snapshots.
ASCII grapheme/scalar offsets use no indexes. The source measured here still
scanned ASCII words on each query; the October 8 changes below cache those queries
too. Shared index memory is outside the retained
text/formatting estimate returned by `history_bytes()`.

## Editing and replacement

The unchanged local-edit workload averages 2,000 one-character insert/undo
pairs in short Unicode paragraphs. The updated all-feature release run measured
1.03 / 1.08 / 1.09 µs per pair for 100 / 10,000 / 100,000 paragraphs. This
confirms that localized editing does not copy the entire document.

The new batch workload replaces 10,000 occurrences of `match` with
`replacement`, then undoes the operation. After one warmup iteration, 50
iterations averaged 446.91 µs per replace-all/undo pair. Batch replacement
builds each affected paragraph once and produces one history delta, rather
than repeatedly rebuilding a paragraph or shifting later match coordinates.
This measurement used a flattened text copy for explicit search; single-paragraph
searches now borrow text, as measured below.

## October 8 cleanup measurements

The expanded `benches/editing.rs` harness was run against a snapshot of the
working tree before this cleanup and the updated source. Both used Rust 1.99.0,
the same locked dependencies, default features, and separate target directories.
The table reports the median of three sequential runs for each version; values
are elapsed-time averages in microseconds per operation.

| Operation | Before (µs) | After (µs) |
| --- | ---: | ---: |
| ASCII word backward + forward, cold | 654.12 | 791.77 |
| ASCII word backward + forward, warm | 676.57 | 0.09 |
| 1,000 long literal matches | 2,396.17 | 326.87 |
| 10,000 replacements + undo | 394.10 | 327.41 |

The ASCII workload repeats `A short paragraph with ASCII words. ` 10,000
times (360,000 bytes), starts the caret 90% through the paragraph, and averages
2,000 warm word-movement pairs. First use now builds a lazy word index; subsequent
queries use binary searches. Cold navigation includes index construction and
can cost more than one scan. ASCII grapheme/scalar navigation remains index free.

The literal workload searches a 1,088-byte query repeated 1,000 times in a
single paragraph and averages 50 searches. Borrowing the paragraph avoids a text
copy, and reusing one literal searcher avoids rebuilding its query preprocessing
for every accepted match. Rejected grapheme or word boundaries still retry
overlapping candidates. These timings describe the stated workloads, not every
search pattern or document size.

## Accessibility navigation

The AccessKit workload in `benches/editing.rs` is enabled with
`cargo bench --locked --features accesskit --bench editing`. It builds a tree
for 100 or 10,000 populated `aé👩‍💻` paragraphs and a trailing empty paragraph.
After initial tree construction, it measures 2,000 position encode/decode
roundtrips near the document end and 200 pairs of forward/backward caret moves
and tree updates. Both sources used the same harness, locked dependencies, and
release profile on October 8; values are medians of three sequential runs.

| Populated paragraphs | Operation | Before (µs) | After (µs) |
| ---: | --- | ---: | ---: |
| 100 | Position roundtrip | 0.12 | 0.05 |
| 10,000 | Position roundtrip | 34.74 | 0.04 |
| 100 | Paired selection updates | 16.72 | 0.32 |
| 10,000 | Paired selection updates | 2,110.16 | 6.83 |

Content validation compares a shared identity token instead of scanning all
paragraphs. Run-ID lookups use a cached index, rebuilt after content edits.
Selection/label updates reuse paragraph nodes and their run index. The editor
node's child list still needs to be cloned for selection updates, so that work
continues to scale with paragraph count. Initial trees and content edits still
visit every paragraph; this benchmark does not measure platform screen readers.

The editing harness also checks ordinary literal queries on 100,000 short
Unicode paragraphs, including matches, misses, and queries longer than every
paragraph. Those searches now borrow paragraph text and skip paragraphs shorter
than the query. At that point, cross-paragraph, case-insensitive, and whole-word
queries used the flattened-text path; the next section measures the updated
paragraph-local search.

## October 9 first-pass release-candidate search

The expanded `benches/editing.rs` harness was copied into the October 8 baseline
commit `1ee61fe` and run against that source and the updated 1.0 working tree.
Both used Rust 1.99.0, the same lockfile, default features, Cargo's default release
profile, and separate target directories on the same Linux machine. The table
reports medians of three sequential runs of each version after the automated
checks completed. Values are elapsed-time averages in microseconds per operation.
These measurements precede the selection-near navigation update described below.

| Operation | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 100,000 paragraph literal matches | 9,772.00 | 9,758.32 |
| 100,000 paragraph lowercase whole-word matches | 75,432.10 | 65,228.91 |
| 100,000 short paragraphs, long lowercase whole-word query miss | 61,856.12 | 5,879.30 |
| Find next from document start, 100,000 paragraphs | 45,248.51 | 0.38 |
| Find previous near document start, 100,000 paragraphs | 45,130.72 | 0.61 |
| 10,000 replacements + undo | 276.93 | 290.96 |

The navigation workload repeats `MATCH match café\n` 100,000 times plus a
trailing empty paragraph, with case-insensitive whole-word search for `match`.
Each of 100 iterations resets the caret to document start for find-next or the
start of paragraph 1 for find-previous. Navigation retains only its candidate
ranges and stops when the answer is known. These results measure finding matches
near the beginning. At this first-pass stage, navigation still visited matches
from document start; backward wrapping, missing queries, and queries with
paragraph breaks could scan the entire document.

The full-search workloads repeat `A short paragraph with Unicode café 👩‍💻.\n`
100,000 times. The literal query is `Unicode`, the lowercase whole-word query is
`unicode`, and the long miss uses the 1,088-byte repeated query from the literal
search benchmark. Full matches/misses average 20 operations, except lowercase
whole-word matches, which average 10. Queries without paragraph breaks now
prepare lowercase text and word boundaries independently for each paragraph,
avoiding a full-document temporary copy. Needles longer than the lowercase
paragraph are skipped before word indexing or literal-search preprocessing;
length comparison follows lowercase expansion so `İ` still matches `i\u{307}`.

Batched replacement averages 50 replace-all/undo operations after a warmup.
Its full-harness median increased by 5.1% in that first-pass comparison. The
improvements target find navigation and paragraph-local search; they do not
imply faster timings for every operation. Initial Unicode indexes, query size,
caret position, and background work still affect results.

## October 9 continuation: search near the selection

The expanded navigation workload was compared against the first-pass 1.0
snapshot and the continuation source. Each source was built in an independent
Cargo target directory; distinct binary hashes were verified before running.
Both used Rust 1.99.0, locked dependencies, default features, and the default
release profile on the same Linux machine. The `search_navigation()` workload
was isolated from `benches/editing.rs`, with each timed loop capped at 20
iterations for both sources. The table reports the median of three sequential
runs per source, in microseconds per operation.

| Operation, 100,000 paragraphs | First pass (µs) | Continuation (µs) |
| --- | ---: | ---: |
| Find next near middle | 15,292.91 | 0.55 |
| Find previous near middle | 14,140.65 | 0.47 |
| Find next near end | 29,222.06 | 0.50 |
| Find previous near end | 28,284.63 | 0.45 |
| Find next wrapped from document end | 28,329.03 | 0.44 |
| Find previous wrapped from document start | 28,381.12 | 0.47 |

The text and search options are the same `MATCH match café\n` workload used
above. Middle queries start in paragraph 50,000; end queries start in paragraph
99,999. Find-next starts just after `MATCH` and selects `match`; find-previous
starts at `match` and selects `MATCH`. The wrap cases start at the document's
final caret or initial caret and select the first or last accepted match.

These repeated-paragraph queries improved from roughly 14 to 29 ms down to about 1 µs.
The small after-values are sensitive to timer resolution and background work;
their last digits do not indicate a precision guarantee. Navigation now starts
at the selection boundary paragraph and traverses paragraph indexes in the
requested direction. Wrapping searches a bounded second interval, so wrapping
backward from the beginning can find a match directly in the last populated
paragraph. Within each visited paragraph, matching still proceeds forward from
its beginning, preserving nonoverlapping matches and complete lowercase context.

The results describe nearby matches in short paragraphs. Missing queries can
still visit every paragraph, large visited paragraphs still require text scans,
and queries containing paragraph breaks retain the flattened document-wide
match stream. The optimization does not make every search constant time.

## October 9 continuation: whole-word searches with no matches

Two copies of the same source snapshot were compared, differing only in
`src/search.rs`. The baseline used the search implementation at commit
`15bdda0182b6bf01877c39be1acef6c0536306ac`; the updated source defers word-boundary
indexes and lowercase coordinate maps until a literal candidate appears.
Both were built with Rust 1.99.0, locked dependencies, default features,
Cargo's default release profile, and separate Cargo target directories on the
same machine. Distinct benchmark binary hashes were verified before timing.

The four full-search workloads from `benches/editing.rs` were isolated in an
otherwise identical standalone harness. Each source ran three times, alternating
baseline and updated binaries. The table reports the median of those runs, in
microseconds per search. Each run averages 20 missing searches and 10 matching
searches without an explicit warmup. The document repeats
`A short paragraph with Unicode café 👩‍💻.\n` 100,000 times. Missing queries use
`absent`; matching queries use `Unicode` with case-sensitive whole-word search
or its lowercase equivalent with case-insensitive whole-word search.

| Operation, 100,000 paragraphs | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Whole-word query, no matches | 48,780.87 | 3,372.72 |
| Lowercase whole-word query, no matches | 59,961.75 | 7,737.62 |
| Whole-word query, 100,000 matches | 59,849.26 | 59,858.88 |
| Lowercase whole-word query, 100,000 matches | 64,018.01 | 64,447.86 |

The missing queries improved by about 14× and 8× on this workload. Matching
queries retained similar timings because their Unicode indexes are still
needed. Every paragraph is still visited, case-insensitive searches still build
lowercase text, and paragraphs with rejected literal candidates can still need
word indexing. This change avoids preprocessing paragraphs without candidates;
it does not cache whole-word results across searches.

## October 9 continuation: IME previews and import ownership

The expanded editing and rendering harnesses were copied into baseline commit
`b348a4552e2d4b22fdcd55063fe4a105e79a80cb` and compared with the cleanup source.
Both used Rust 1.99.0, locked dependencies, the `egui` feature, Cargo's default
release profile, and separate target directories on the same Linux machine.
Distinct binary hashes were verified before timing. The table reports medians
of three alternating baseline/current runs of each complete harness, in
microseconds per operation.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 100 paragraphs, preedit update + frame | 47.08 | 31.05 |
| 10,000 paragraphs, preedit update + frame | 3,299.91 | 331.50 |
| 100,000 paragraphs, plain-text fragment import | 16,940.19 | 14,573.24 |
| 100,000 paragraphs, native document snapshot import | 26,147.35 | 23,311.19 |

Preedit uses the same unique Unicode paragraphs and 800×600 scrolling viewport
as the idle/edit workload above. After those measurements, the widget receives
focus, starts composition at the middle paragraph, and warms three frames.
Timed updates alternate `preedit x` and `preedit`, with the preedit selection
covering the complete text. The 100-paragraph case averages 1,000 updates; the
10,000-paragraph case averages 100. Assertions verify composition remains active
and the committed document remains unchanged. This measures warm repeated
preedit frames; it excludes native IME interaction and GPU submission.

The 10,000-paragraph preedit sample is about 10× faster. The preview now retains
its paragraph layout cache across text updates, avoiding repeated layout jobs
for unchanged paragraphs. Preview construction still clones the document's
paragraph references, and cache updates still visit document geometry.

Import repeats `A short paragraph with Unicode café 👩‍💻.\n` 100,000 times
plus a trailing empty paragraph. Snapshot bytes are encoded before timing.
Each case averages 20 complete import/destruction operations. Imports move the
paragraph vector from their temporary document or fragment, removing a vector
allocation and paragraph reference-count updates. Span normalization also
reuses owned vectors for ASCII or uniform Unicode text. Existing idle/edit
timings remained in a similar range; these measurements do not establish a
latency improvement for every operation.

## October 9 continuation: cursor-only previews and accessibility edits

A snapshot containing the preceding IME-preview/import cleanup was compared
with the cursor and accessibility continuation. The expanded harnesses were
identical in both sources and built in separate target directories with Rust
1.99.0, locked dependencies, the `egui,accesskit` features, and Cargo's default
release profile on the same Linux machine. Distinct binary hashes were checked
before three alternating baseline/current runs of each complete harness. The
table reports medians in microseconds per operation.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 100 paragraphs, preedit cursor + frame | 13.01 | 7.57 |
| 10,000 paragraphs, preedit cursor + frame | 292.03 | 7.70 |
| 100 paragraphs, accessible local edit + frame | 351.47 | 152.13 |
| 10,000 paragraphs, accessible local edit + frame | 60,715.67 | 19,726.24 |
| 100 paragraphs, direct AccessKit edit/update pair | 22.84 | 2.39 |
| 10,000 paragraphs, direct AccessKit edit/update pair | 2,456.45 | 58.62 |

Cursor movement follows the focused preedit workload above, fixes text at
`preedit`, warms three frames, then alternates native selections `0..3` and
`0..7`. Iteration counts remain 1,000 for 100 paragraphs and 100 for 10,000.
Assertions verify active composition and unchanged committed content. Cursor
changes now update preview coordinates without cloning the document or
rebuilding its text and layout; the 10,000-paragraph sample is about 38× faster.

Accessible frames use a fresh egui context with AccessKit enabled, the same
unique Unicode paragraphs and scrolling viewport, three warmup frames, and an
unfocused widget. Each iteration inserts one character into the middle
paragraph, renders, undoes, and renders again; timing is divided by two.
Rendering asserts that editor and accessibility errors remain empty. Snapshots
share unchanged paragraphs' text runs and local geometry across edits, reducing
the 10,000-paragraph sample by about 3×. Each frame still publishes all paragraph
and run nodes, and content changes still rebuild the run-location index.

Direct AccessKit uses the existing `aé👩‍💻` paragraph workload. Each of 200
iterations inserts a character near the document end, updates the tree, undoes,
and updates again; its reported time covers the complete pair. Equal-count
updates affecting at most one paragraph now retain paragraph storage and change
only the affected run-index entries. This sample improved by about 42× at
10,000 paragraphs. Content updates still visit paragraph references and rebuild
the editor's child list; larger or structural edits retain occurrence-aware
matching. These headless measurements exclude native assistive technology and
GPU submission.

## October 9 continuation: literal navigation, sparse replacement, and decoding

A snapshot containing the preceding cursor-only preview and accessibility
cleanup was compared with this continuation. Identical expanded harnesses were
built in separate target directories using Rust 1.99.0, locked dependencies,
the `egui,accesskit` features, and Cargo's default release profile on the same
Linux machine. Distinct binary hashes were verified before three alternating
baseline/current runs of each complete harness. Values below are medians in
microseconds per operation.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 100,000 paragraphs, native document snapshot import | 21,641.39 | 18,530.15 |
| One long Unicode paragraph, native snapshot import | 2,614.24 | 1,317.86 |
| Long Unicode paragraph, nearby literal find-next | 2,402.24 | 0.23 |
| Long Unicode paragraph, nearby literal find-previous | 2,397.14 | 0.22 |
| Sparse replace-all + undo, 10,000 untouched 29-byte paragraphs | 773.47 | 563.89 |
| Sparse replace-all + undo, 10,000 untouched 1,160-byte paragraphs | 2,738.20 | 2,081.20 |
| 100 paragraphs, accessible local edit + frame | 163.35 | 139.50 |
| 10,000 paragraphs, accessible local edit + frame | 22,330.94 | 19,083.58 |

The long snapshot contains `café 👩‍💻. ` repeated 100,000 times: 1,900,000
UTF-8 bytes in one uniformly styled paragraph. Bytes are encoded before timing;
50 iterations include decoding and destruction. The many-paragraph case keeps
the preceding workload and 20 iterations. Import validates borrowed text before
retaining it and merges validated spans in place. CR/LF rejection checks bytes
instead of decoding every Unicode scalar. UTF-8 checks, canonical span rules,
error precedence, and lazy navigation indexes remain intact. The long sample
uses about half the previous time; the many-paragraph sample uses about 14% less.

Literal navigation repeats `café match 👩‍💻 ` 50,000 times, making a
1,200,000-byte paragraph. The caret starts near the match at repetition 45,000;
each of 100 iterations resets it and finds the next or previous match. Full
paragraph grapheme validation is warmed before timing. Case-sensitive queries
without whole-word matching can scan directly from the selection when their
first Unicode scalar occurs only once in the query, which rules out overlapping
matches. Other queries retain the original forward scanner, and all candidates
are validated against the original paragraph's grapheme boundaries. The tiny
warm averages include selection reset and are sensitive to timer resolution;
these results exclude cold index construction and do not describe missing,
whole-word, case-insensitive, overlapping, or cross-paragraph queries.

Sparse replacement places `match` in the first and last paragraphs, surrounding
10,000 unchanged paragraphs containing `untouched café 👩‍💻. ` repeated once
or 40 times. After one replace/undo warmup, each sample averages 50 replacements
of both matches with `replacement`, followed by undo. The history byte limit is
64 MiB so the larger contiguous undo delta remains available. Complete untouched
paragraphs stay shared until a text join requires materializing them; joins still
normalize grapheme boundaries and formatting. These samples use 24 to 27% less
time. Searching, paragraph vectors, and contiguous history deltas still scale
with the intervening document. Dense replacement did not improve in this run:
10,000 replacements plus undo measured 297.16 µs before and 310.50 µs after.

Accessible frames retain the preceding workload and iteration counts. Text runs
now register hover widgets directly within their paragraph UI, avoiding a
separate UI allocation per run while preserving hierarchy, geometry, enabled
state, and focus behavior. Both samples use about 15% less time. Every frame
still publishes all nodes; native assistive technology and GPU submission are
excluded. Ordinary idle, edit, and preedit frames remained in a similar range.

## October 9 continuation: word-index prefixes and dense replacement

A snapshot containing the preceding literal-navigation, sparse-replacement,
decoding, and hover-widget cleanup was compared with this continuation. Both
sources used identical expanded harnesses, Rust 1.99.0, locked dependencies,
the `egui,accesskit` features, Cargo's default release profile, and separate
target directories on the same Linux machine. Distinct binary hashes were
verified before three alternating baseline/current runs of each complete
harness. The table reports medians in microseconds per operation.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Long Unicode paragraph, sparse whole-word find | 7,637.80 | 97.54 |
| Long Unicode paragraph, whole-word find-next from start | 7,530.34 | 0.23 |
| 100,000 paragraphs, whole-word find with matches | 47,239.33 | 37,380.18 |
| 100,000 paragraphs, lowercase whole-word find with matches | 57,604.07 | 48,152.90 |
| 10,000 ASCII matches, replace-all + undo | 290.54 | 229.50 |
| 10,000 styled Unicode matches, replace-all + undo | 6,960.98 | 6,627.06 |
| 100 paragraphs, accessible local edit + frame | 127.19 | 117.94 |
| 10,000 paragraphs, accessible local edit + frame | 17,216.56 | 15,766.88 |

Sparse whole-word search uses one 1,250,006-byte paragraph: `match ` followed by
`other café 👩‍💻. ` repeated 50,000 times. The case-sensitive whole-word query
is `match`, whose only result is `0..5`. Grapheme validation is warmed before
timing. Full find averages 50 searches; find-next averages 100 searches, each
resetting selection to the start. Word-boundary indexes now extend through the
prefix needed by candidates, retaining earlier boundaries for overlapping
retries. The complete find still scans the remaining text for other literals,
but avoids segmenting and allocating a word index for that suffix; this sample
is about 78× faster. The tiny warm find-next average is sensitive to timer
resolution and excludes initial grapheme indexing. Unicode segmentation can
inspect beyond the candidate to determine a boundary, later candidates still
extend the index, and case-insensitive search still lowercases the complete
visited text.

The existing many-paragraph whole-word workloads keep their short Unicode
paragraphs, matching query, and iteration counts. They use about 21% less time
for case-sensitive matching and 16% less for lowercase matching because each
paragraph's trailing words do not need boundary indexing after its final
candidate. Word-index storage is still local to each search; no results are
cached between queries.

The ASCII replacement workload remains `match ` repeated 10,000 times. The new
styled Unicode case repeats `match café 👩‍💻 ` 10,000 times in one
240,000-byte paragraph, alternating bold and italic runs. Its canonical TLFR
snapshot is assembled and decoded before timing to avoid thousands of setup
edits. Both cases replace every `match` with `replacement`, undo, warm one
pair, then average 50 pairs. Replacement prepares normalized chunks once and
reuses the valid, ordered, nonoverlapping ranges emitted by search. Debug
assertions retain internal validity checks; public range-edit validation is
unchanged. ASCII replacement uses about 21% less time. The styled Unicode
sample uses about 5% less time, with segmentation and paragraph rebuilding
still dominating its cost. Sparse replacement remained in a similar range.

Accessible frames retain the preceding workload and iteration counts. Cached
run nodes own text, character lengths, style properties, and line links.
Publication clones their properties and updates current bounds and scaled
character geometry. Builder-only scalar offsets and row/style fields are
discarded after construction; static node property metadata remains cached per
run. Every frame still publishes all nodes and clones owned strings and arrays.
Both samples use about 7 to 8% less time; native assistive technology and GPU
submission remain outside these measurements.

The expanded serialization controls measured 100,000-paragraph native export
at 2,751.85 / 2,715.82 µs, HTML export at 2,445.61 / 2,456.89 µs, and a
10,000-span native export at 26.84 / 26.55 µs before/after. Their implementations
were unchanged in the final comparison; these differences do not establish
export gains. Independent TLFR fixtures and HTML tests continue to verify the
persisted bytes and markup.

## October 9 continuation: local Unicode boundaries and native IME ranges

A snapshot containing the preceding changes was compared with the bounded
grapheme checks and egui input cleanup. Both sources used identical expanded
harnesses, Rust 1.99.0, locked dependencies, the `egui,accesskit` features,
Cargo's default release profile, and separate target directories on the same
Intel Core Ultra 5 325 Linux machine. Distinct binary hashes were verified.
Three complete runs of each harness alternated baseline/current, reversing
their order in the second run. The table reports medians in microseconds.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Long Unicode paragraph, middle insert + undo | 3,481.82 | 17.42 |
| Long regional-indicator run, middle insert + undo | 286.74 | 276.75 |
| 10,000 regional flag literal matches | 355.98 | 348.83 |
| 100,000 short Unicode paragraphs, literal matches | 10,264.14 | 4,497.95 |
| 10,000 styled Unicode matches, replace-all + undo | 7,663.22 | 5,341.92 |
| Long native preedit, cursor at start + frame | 44.82 | 37.67 |
| Long native preedit, cursor at end + frame | 205.28 | 93.54 |
| 10,000 paragraphs, accessible local edit + frame | 18,072.73 | 19,094.63 |
| Sparse replace-all + undo, 10,000 unchanged 1,160-byte paragraphs | 2,363.41 | 2,667.84 |

The long editing case uses `café 👩‍💻 नमस्ते 🇺🇸 ` repeated 10,000 times
in one 460,000-byte paragraph. Selection starts at the middle phrase boundary;
each sample averages 200 single-character insertions followed by undo. The
original source and its selection are retained across pairs. Previously, every
rebuilt Unicode paragraph allocated and populated its full grapheme index to
validate the new caret. Validation, style lookup, and snapping now reuse an
existing index or inspect up to 64 UTF-8 bytes on either side of the queried
scalar boundary. Missing context initializes the original full index once,
which subsequent queries reuse. The ordinary long-paragraph editing sample is
about 200× faster; copying paragraph text still scales with its size, and
nonuniform style normalization can still require full segmentation.

The contextual controls use `🇺🇸` repeated 10,000 times in one 80,000-byte
paragraph. Editing inserts `🇨🇦` at the midpoint and undoes it, averaging 100
pairs. Its new caret requires regional-indicator parity beyond the local
window, so each rebuilt paragraph falls back to its full index. All-match
search warms one query, then averages 50 searches with 10,000 results each.
Both controls stayed in a similar range. Tests also cover long emoji,
combining-mark, and Indic contexts, cold and indexed snapping at every byte,
joined editing carets, and index reuse. Bounded attempts avoid repeatedly
rescanning the complete prefix of a contextual run.

The existing short-paragraph literal and styled replacement workloads retain
their inputs and iteration counts. Boolean boundary checks avoid eager
indexing for ordinary local contexts. Literal matching uses about 56% less
time; styled Unicode replacement uses about 30% less time in this comparison.
These results describe their measured cache and match patterns.

The native IME case uses `café 👩‍💻 ` repeated 10,000 times: 180,000 UTF-8
bytes and 90,000 scalars. After three warm frames, each sample averages 100
native Preedit events with the same text and a caret at scalar zero or the end.
Event text is cloned inside timing, and frames retain the cached preview.
Scalar-range conversion now walks through the requested endpoint once,
instead of counting the complete text and independently scanning both
endpoints. Start/end frames use about 16% / 54% less time. Preview comparison,
text copying, caret geometry, and rendering remain part of these measurements.
Word-selection snapping also reuses paragraph boundary queries; word
segmentation still visits the prefix through the selected word.

Cold-query timing reflects the change in when indexes are built. The initial
position validation dropped from 3,466.17 to 0.91 µs. The first paragraph
down/up pair, timed after setting selection, increased from 3,455.26 to
6,641.14 µs: selection previously built the source paragraph's full index,
whereas the movement now builds both paragraphs' indexes. Warm down/up pairs
remained at 0.04 µs. Grapheme counting and index conversion continue to require
full indexing.

Other controls show the practical limits of this change. Accessible edit
frames took about 6% longer. The larger sparse-replacement median increased
about 13%, with current samples ranging from 2.29 to 6.28 ms versus baseline
2.28 to 2.40 ms. Import, export, and ordinary idle frames stayed close; the
results establish gains for the workloads above, with no general frame-time
improvement claimed. Full release checks passed, including all eight feature
combinations, optimized search/replacement oracles, native-host tests, Clippy,
docs, and tests/compilation from the extracted Cargo package.

## October 9 continuation: adjacent grapheme movement and structural layouts

The preceding source was compared with shared boundary queries for adjacent
grapheme movement and a smaller structural layout lookup. Both versions used
the same expanded harnesses, Rust 1.99.0, locked dependencies, the
`egui,accesskit` features, and Cargo's default release profile on the Intel
Core Ultra 5 325 Linux machine. Saved baseline and current executables came
from separate build directories, with distinct SHA-256 hashes verified before
measurement. Three complete runs of each harness alternated baseline/current,
reversing the order for the second run. The table reports medians in microseconds.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Long Unicode paragraph, first grapheme backward/forward pair | 3,259.41 | 1.13 |
| Long Unicode paragraph, repeated grapheme backward/forward pair | 0.09 | 0.05 |
| Long Unicode paragraph, insert + backspace + two undos | 3,286.53 | 31.90 |
| Long Unicode paragraph, insert + delete + two undos | 3,278.41 | 32.11 |
| 100 paragraphs, split or undo + frame | 26.73 | 22.51 |
| 10,000 paragraphs, split or undo + frame | 511.84 | 193.54 |
| 10,000 paragraphs, idle frame | 8.32 | 8.45 |
| 10,000 paragraphs, local edit + frame | 203.58 | 192.49 |
| Long regional-indicator run, middle insert + undo | 263.44 | 260.84 |

Navigation uses the existing 460,000-byte paragraph, with the caret 90% through
it. The first backward/forward pair is measured once per run after selection
validation; subsequent pairs average 2,000 operations. The baseline builds the
complete grapheme index on its first move. Adjacent movement now snaps from
one byte before or after the requested offset, reusing the existing bounded
boundary checks. Ordinary local movement does not allocate the full index.
Tiny warm timings and single-query cold timings remain sensitive to timer
resolution. Grapheme counting and index conversions still build full indexes;
long contextual sequences still fall back to the shared index.

The deletion cases start at the paragraph's midpoint. Each averages 200 cycles:
insert `x`, delete the preceding or following grapheme, then undo both edits.
Deleting immediately after insertion previously indexed every newly rebuilt
Unicode paragraph. Both samples now use about 100× less time. Paragraph text
copying and nonuniform span normalization retain their existing costs.

The structural frame cases use the existing unique Unicode paragraphs and
headless scrolling widget. Each sample averages 1,000 split/undo pairs at 100
paragraphs or 100 pairs at 10,000 paragraphs, with one frame after each action.
Unchanged cache entries before and after the affected range remain in the
paragraph vector; only its changed middle needs a lookup table. Font or
appearance invalidation recreates entries directly. The larger sample uses
about 62% less time. Geometry rebuilding still visits the complete document,
and native rendering is outside this measurement.

Import/export, search/replacement, idle rendering, word navigation, and the
regional-indicator controls stayed in similar ranges. Unicode tests compare
cold and indexed navigation at every byte with complete segmentation, including
overflow offsets and long contextual clusters. Structural layout tests compare
cached geometry, text, markers, and offsets with a fresh cache after splits,
undo, rich paste, appearance changes, and full replacement. All automated
release checks passed offline, including the eight feature combinations,
optimized Unicode and search/replacement checks, native-host tests, Clippy,
docs, and extracted-package validation.

## October 9 continuation: shared IME snapshots and export cleanup

The preceding source was compared with internally shared composition snapshots
and consolidated document/fragment plain-text export. Both used identical
expanded harnesses, Rust 1.99.0, locked dependencies, `egui,accesskit`, and the
default release profile on the same Intel Core Ultra 5 325 Linux machine.
Baseline and current sources used separate build directories; saved executable
SHA-256 hashes were distinct. Three complete runs alternated baseline/current,
reversing the order for the second run. The table reports medians in microseconds.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Long preedit, idle frame | 21.32 | 6.63 |
| Long preedit, identical update + frame | 23.06 | 10.69 |
| Long preedit, cursor update + frame | 72.38 | 70.51 |
| Long preedit, native cursor at start + frame | 34.27 | 19.26 |
| Long preedit, native cursor at end + frame | 85.39 | 71.29 |
| Long preedit, changed text + frame | 40,818.64 | 40,082.71 |
| 10,000 paragraphs, idle frame | 7.76 | 7.72 |
| 10,000 paragraphs, local edit + frame | 195.83 | 192.30 |
| 10,000 paragraphs, split or undo + frame | 196.18 | 191.58 |

The long-preedit fixture repeats `café 👩‍💻 ` 10,000 times: 180,000 UTF-8
bytes and 90,000 scalars. After three warm frames, idle, identical-update, and
cursor-update samples average 200 frames each. Cursor updates alternate between
the beginning and end. Text updates average 20 frames, alternating the fixture
and an appended `x`, with the cursor at the start. Each iteration checks the
preedit byte length; full text equality is checked after timing. Existing native
event workloads retain their 100-frame samples, including event text cloning.

The widget now retains an immutable composition snapshot instead of cloning its
string every frame. Its preview shares that snapshot and uses pointer equality
before comparing changed text. Identical updates retain the same snapshot.
Shared updates copy incoming text directly, preserving earlier values; exclusive
updates reuse their text buffer. The public `Composition` type and borrowed
editor accessor retain their existing interfaces. Idle and identical-update
frames use about 69% and 54% less time. Native cursor-at-start/end samples use
about 44% and 17% less time.

Cursor-only updates still compute preview positions through the requested
prefix, and changed text still rebuilds the preview and shapes the changed
paragraph. Those controls stayed close to the baseline. Ordinary edit/split
frames, import/export, and search/replacement also remained in similar ranges;
the export consolidation establishes shared implementation, without an export
speedup claimed. These are headless measurements, excluding native rendering.

Regression checks retain snapshots across valid and invalid updates, cursor
changes, commit, cancel, and undo. They also verify exclusive buffer reuse,
preview snapshot sharing, and unchanged preview document/layout reuse. Automated
release checks cover all feature combinations and the extracted Cargo package.

## October 9 continuation: localized inline formatting

The preceding source was compared with paragraph-local style patching. Both
used the same expanded harnesses, Rust 1.99.0, locked dependencies,
`egui,accesskit`, and the default release profile on the Intel Core Ultra 5 325
Linux machine. The checkout was built before and after the change; saved
executables had distinct SHA-256 hashes. Three complete runs alternated
baseline/current, reversing the order for the second run. Medians are in
microseconds.

| Workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 10,000 style runs, local unchanged formatting | 56.70 | 0.09 |
| 10,000 style runs, local formatting + undo | 44.72 | 12.91 |
| 10,000 style runs, full unchanged formatting | 69.18 | 9.70 |
| 10,000 style runs, full formatting + undo | 56.73 | 53.78 |
| 10,000 style runs, clear formatting + undo | 42.85 | 42.42 |
| One style run, local formatting + undo | 0.24 | 0.24 |
| One style run, clear formatting + undo | 0.22 | 0.25 |
| 10,000 paragraphs, idle frame | 8.33 | 8.40 |
| 10,000 paragraphs, local edit + frame | 199.46 | 198.67 |

The larger formatting fixture repeats `match café 👩‍💻 ` 10,000 times,
with alternating bold/italic runs covering 240,000 UTF-8 bytes. Local selection
covers four ASCII graphemes inside its middle run. Unchanged commands request
underline removal, averaging 5,000 local or 500 full-selection operations.
Changed commands add underline and undo, averaging 1,000 local or 100 full
operations. Clear-formatting/undo averages 100 operations. Snapshot equality is
checked outside timing; local undo also verifies selection restoration.

Formatting now locates the selected runs with binary search and checks whether
any style changes before allocating replacement runs. Actual changes patch
the affected runs and copy canonical prefix/suffix runs directly, merging their
boundaries. Paragraph text and navigation indexes remain shared. Small
unchanged selections avoid rebuilding unrelated runs, while local changed
formatting uses about 71% less time in this fixture. Full unchanged formatting
uses about 86% less time; it still visits all selected styles. Changed formatting
still copies the complete run array, and clearing a full paragraph still
processes every run.

Full changed formatting and clear-formatting controls stayed close. The
one-run clear-formatting median rose by 0.03 µs. Most editing, import/export,
search, and large-document frame controls remained close, but the 100-paragraph
idle/local-edit frame medians rose from 7.36/21.03 to 8.21/25.33 µs, and the
long literal-miss median rose from 213.74 to 258.83 µs. These samples establish
the formatting gains above; they do not establish a general search or rendering
speedup. Single-query cold and submicrosecond timings remain sensitive to timer
resolution.

Regression checks compare every valid range in mixed Unicode paragraphs and
empty paragraphs with per-grapheme styles, including color changes and clearing
attributes. They verify canonical run merging, shared text/indexes, unchanged
allocations/content identity, and undo/redo. Editor checks preserve directional
selections and redo through unchanged commands, and update typing style when
only paragraph breaks are selected. Automated release checks cover all feature
combinations and the extracted Cargo package.

## Changes since the recorded runs

A later improvement pass changed several measured paths after the October 9
runs above, whose numbers were not re-recorded. The workloads below were
measured during that pass, outside the controlled alternating
baseline/current comparisons used above; the machine, run counts, and
background load were not recorded with them. Treat them as magnitudes, not
comparable medians. The two idle-frame rows correspond to the rendering
harness's idle workloads, where other harness rows stayed roughly unchanged;
the remaining rows used workloads that the harnesses do not include.

| Workload | Before | After |
| --- | ---: | ---: |
| 10,000 paragraphs, idle frame | 7.6 µs | 11.0 µs |
| Idle frame with a long preedit | 6.7 µs | 20 µs |
| Mixed-style typing in a 460 KB Unicode paragraph, per keystroke | about 5.5 ms | about 20 µs |
| Enter + undo at the end of a huge paragraph | 5.1 ms | 0.3 µs |
| `Paragraph::scalar_count()`, 2.4 MB of CJK text | 2.4 ms | 0.14 ms |
| Retained history per Enter, 10,000-item list | 2.0 MB | 0.64 MB |
| Direct AccessKit update after Enter, 100,000 paragraphs | 26.5 ms | 0.27 ms |
| Egui accessibility geometry, 40,000 characters | 68.5 ms | 3.5 ms |
| Egui accessibility after Enter at the top, 2,000 paragraphs | 34 ms | 0.78 ms |
| Egui relayout after Enter in a 10,000-item list | 4.2 ms | 2.9 ms |
| Egui pass for another viewport or a hidden frame, 2,000 paragraphs | up to about 294 ms | no relayout |

At that stage, idle frames became slower because each frame requested the visible
galleys again, preventing stale texture coordinates after a font-atlas rebuild.
The later retained-paint measurements below revisit that cost. In
exchange, other viewports' passes and frames that hide the widget no longer
relay out the document. Direct AccessKit structural edits rebuild only the
replaced paragraphs, and egui accessibility keeps paragraph node IDs across
structural edits and reuses runs of renumbered list items. Span normalization
checks run boundaries locally instead of segmenting a long mixed-style
paragraph, Enter at a paragraph end keeps the existing paragraph, scalar
counting no longer builds an index, and history charges each change's larger
side once.

One trade-off was noted without a harness row: long non-ASCII paragraphs now pay
Unicode word segmentation for accessibility word starts, about twice the
previous per-keystroke accessibility cost at 10 to 200 KB; ASCII paragraphs skip it.

A subsequent feature pass added computed list numbering, fill colors, soft line
breaks, hyperlinks, and block quotes without re-running the harnesses. Ordered
items now store only optional explicit starts, so list edits no longer rewrite
the following items: displayed numbers are computed in one pass after a change
to paragraph kinds or count, then cached, and egui rebuilds only markers whose
number changed. The two 10,000-item list rows above predate this model. With
links supported, typing measured during that pass took about 4 to 5 µs per
keystroke in a paragraph with 1,000 style runs and 76 to 95 µs with 20,000 runs,
the magnitude measured before links were added; these figures carry the same
caveats as the table above.

On October 20, 2026, the complete rendering harness was run before and after
making scalar-count fallbacks lazy in caret and character-offset queries, with
Rust 1.99.1, locked dependencies, all features, and the default release profile
on the same Linux machine. Each version ran once, without
`TEXTLOOM_BENCH_QUICK`; these are workload averages, not medians or confidence
intervals. The long Unicode preedit workload improved from 31.40 to 22.02 µs
per idle frame, from 34.43 to 23.98 µs per identical update/frame, and from
42.07 to 34.72 µs per native cursor-at-start/frame. A valid offset at byte zero
now avoids scanning the complete paragraph for an unused fallback. Cursor-at-end
and generic cursor-update timings stayed similar. Cursor-only frames with
100 and 10,000 paragraphs both remained about 13 µs.

The same review measured copying five bytes near the end of documents containing
100 or 100,000 plain Unicode paragraphs. Each binary ran 2,000 captures per
sample, with three alternating before/after samples using Rust 1.99.1 and the
default release profile. Median capture time changed from 0.190 to 0.117 µs for
100 paragraphs and from 511.268 to 0.121 µs for 100,000 paragraphs. Selections
without ordered items now skip scanning earlier paragraphs for list numbering.
Captures containing ordered items still restore that context. The workload is
included in `benches/editing.rs`; these results apply to the stated small
selection, not whole-document copies.

Repeated `is_modified()` calls also now reuse their content comparison until
the next edit or history replay. In a separate single before/after release run
on 100,000 paragraphs, checks after an edit at the end or after undoing that
edit averaged about 36.6 µs before caching; cached reads were below 0.01 µs.
The first content comparison can still scan the document. The editing harness
now measures repeated dirty and restored-state checks separately.

An isolated release measurement rebuilt egui accessibility snapshots eight times
from retained layouts of one paragraph with alternating red and blue characters.
Before/after averages were 11.772/4.262 ms for 4,000 style runs and
141.658/17.178 ms for 16,000 runs. Looking up each run's formatting section now
uses binary search instead of scanning from the first section. These single-run
measurements exclude shaping and platform screen readers. The rendering harness
now includes a related formatting-edit/frame workload at both sizes, which also
measures layout, painting, and full tree publication.

Literal-search rejection was measured with three alternating before/after runs
using the same October 20 release setup. Each sample timed one cold search,
including lazy grapheme indexing, after constructing the document and query.
For a paragraph containing 16,000 combining acute accents (32 KB), searching for
8,000 accents produced no complete-grapheme match: median time fell from
236.58 to 0.26 ms. For 16,000 repeated `a` + combining-acute graphemes (48 KB),
searching for 8,000 repetitions followed by a final `a` also produced no valid
match: median time fell from 352.30 to 0.53 ms. These are deliberately repetitive
cases, not representative averages for ordinary searches.

Rejected case-sensitive paragraph-local matches without whole-word matching can
skip directly to the next grapheme start. Search allows at most two standard
matcher retries, with a total budget of 64 query bytes to preprocess again.
Further rejections that could hide overlapping matches build one failure table
proportional to the query's byte length and scan the remaining bytes without
repeatedly restarting the string matcher. Patterns that cannot overlap retain
the standard string iterator. The editing harness now includes both rejection
workloads at 1,000 and 16,000 repetitions, with warmed indexes.

A follow-up comparison measured this bounded retry policy against the immediate
overlap-matcher fallback above. Nine alternating release samples each averaged
20 searches of a paragraph beginning with `aaX ` followed by 50,000 repetitions
of `other café 👩‍💻. `. Whole-word search for `aa` rejects the first candidate,
then finds no match in the 1.3 MB remainder. Median time improved from 0.62 to
0.26 ms. Equivalent nonoverlapping queries stayed near 0.10 ms, and the median
for the long repetitive query above remained below 0.6 ms. The editing harness includes these
sparse rejection cases as well; CI applies no timing thresholds.

Numbering-cache retention was measured with seven alternating before/after
release runs. Each sample averaged 100 changes to the first paragraph of an
otherwise ordered document, alternating body/quote or heading levels and reading
the final item's number after each edit. Construction, disabling history, and
initial cache warming occurred before timing. At 100,000 paragraphs, median time
fell from 801.293 to 0.187 µs for body/quote and from 745.400 to 0.172 µs for heading
levels. At 100 paragraphs, the corresponding medians were 0.688/0.158 and
0.669/0.140 µs. These changes have identical effects on list numbering, so they
now preserve the cached ordinals; egui also skips scanning subsequent markers.
The core-only measurements exclude layout and painting. The editing harness
includes both workloads at both document sizes.

Retained painting was measured with five alternating before/after release
processes using egui 0.36.0. Each process rendered five warmup frames followed by
100 measured idle frames in an 800×600 scroll area. The document contained one
paragraph with alternating red and blue single-character spans. Median frame
times fell from 57.591 to 6.404 µs at 1,000 spans, from 740.478 to 6.356 µs at
16,000 spans, and from 3084.217 to 6.236 µs at 64,000 spans. Unchanged visible
galleys are retained between font-cache resets, removing repeated copies and
hashes of their complete layout jobs. The rendering harness includes all three
sizes. These headless timings exclude initial shaping, accessibility publication,
tessellation, and GPU work; they measure idle frames with already retained
layouts, not the cost of editing or initially rendering these paragraphs.

Empty caret insertions were measured with nine alternating before/after release
runs, each averaging 100 operations after constructing a paragraph of 10,000
`é` graphemes with alternating bold/plain spans. Median empty text insertion
fell from 428.364 to 0.021 µs, single-paragraph empty fragment insertion from
450.845 to 0.057 µs, and beginning a composition followed by an empty commit
from 484.458 to 0.032 µs. These operations now return after range validation
without rebuilding the unchanged paragraph. The editing harness includes all
three workloads at 100 and 10,000 spans. Replacing a selection with empty input
still performs deletion, and a fragment containing multiple empty paragraphs
still inserts paragraph breaks.

Zero-index conversion was measured with nine alternating before/after release
runs, each averaging 30 cold operations. Every operation used a fresh editor;
document construction occurred before timing. The large paragraph contained
100,000 repetitions of `é👩‍💻e\u{301}` (1.6 MB). Median conversion from grapheme
index zero fell from 17.950 ms to 0.028 µs, scalar index zero from 2.804 ms to
0.035 µs, and paragraph-down movement from column zero from 11.965 ms to
0.138 µs. The zero-index paths now return without allocating or populating an
index. Baseline timings varied with system load, and the shortest results are
close to timer overhead. The editing harness includes these cold workloads at
100 and 100,000 repetitions; they exclude layout and painting.

Caret link queries were measured with nine alternating before/after release
runs, each averaging 1,000 queries after document construction and caret
placement. One hyperlink covered 100,000 `é` graphemes with alternating bold/plain
spans. Median `selected_link()` times fell from 104.289 to 0.060 µs at the link
start, 102.805 to 0.057 µs at its middle, and 102.622 to 0.058 µs at its end.
The lookup now finds only the target instead of expanding both ends of the
linked range on every toolbar read. Link editing still expands that range.
The editing harness includes all three caret positions at 100 and 100,000 spans;
these core-only timings exclude toolbar rendering.

Transaction lifetime tracking was checked with eleven alternating before/after
release runs using Rust 1.99.1. Each sample averaged 50,000 insert/undo pairs in
one short Unicode paragraph, excluding construction. Median plain edit/undo
time was 0.284/0.291 µs, one transaction per pair was 0.298/0.335 µs, and a nested
transaction per pair was 0.297/0.356 µs. Each transaction scope now allocates a
small lifetime token so moving an editor out cannot permanently disable its
history; ordinary edits allocate no such token. The editing harness includes
the two transaction workloads. These core-only timings describe the cost of
the correctness fix and exclude rendering.

On October 21, 2026, an audit pass measured its fixes with temporary release
probes, deleted afterwards, on a shared machine under heavy background load.
Each row compares builds without and with one change using the same probe,
keeping the best of a few runs; run counts and ordering varied. Treat the rows
as before/after ratios for the stated workloads, not as timings comparable with
the tables above.

| Workload | Before | After |
| --- | ---: | ---: |
| `replace_all()` of two matches 100,000 untouched paragraphs apart | 12.9 ms | 3.2 ms |
| History retained by that replacement | 6.4 MB | 486 B |
| Repeated `selection_style()` after Select All, 100,000 paragraphs | 1,253 µs | 0.03 µs |
| Decoding 10,000 French paragraphs with one bold word near each end | 36.8 ms | 4.7 ms |
| Case-insensitive whole-word find next, middle of a 1.1 MB paragraph | 10,227 µs | 3.5 µs |
| Case-insensitive find next through all 3,592 matches of a 115 KB paragraph | 1,670 ms | 12.9 ms |
| Case-insensitive find next of a two-paragraph query, 100,000 paragraphs | 26,187 µs | 0.31 µs |
| Whole-word `Document::find()`, 100,000 ASCII paragraphs | 34.8 ms | 4.0 ms |
| Constructing a 1 MB ASCII paragraph and its first word move | 12,326 µs | 3,764 µs |
| Egui frame with 8 typed characters at the end of a 92 KB paragraph | 179.9 ms | 24.8 ms |
| Egui Enter + frame, then undo + frame, top of 100,000 paragraphs | 1,102 µs | 48 µs |
| Egui preedit text update + frame, 100,000 paragraphs | 1,526 µs | 33.1 µs |
| Egui frame after another viewport's pass, 10,000 paragraphs | 340.5 µs | 11.3 µs |
| Egui idle frame, 20,000 highlighted matches in a 1 MB paragraph | 1,168.8 µs | 18.8 µs |
| Direct AccessKit update after a keystroke, 100,000 paragraphs | 3.10 ms | 63.5 µs |
| Direct AccessKit update after two edits, 100,000 paragraphs | 20.49 ms | 4.37 ms |
| Egui accessibility snapshot update after Enter or undo, 10,000 paragraphs | 2.57 ms | 0.083 ms |

The sparse replacement places `match` in the first and last paragraphs around
`untouched café` paragraphs; its undo fell from 1.58 ms to 0.36 µs.
Single-paragraph search rows repeat
`Some text with a Match and a test of café 👩‍💻 matches. `, and single presses
start mid-paragraph. The two-paragraph query is `café 👩‍💻.\nA short`, searched
from paragraph 50,000 of `A short paragraph with Unicode café 👩‍💻.` paragraphs.
Whole-word presses in the middle of 1.1 MB Cyrillic, Greek, and space-separated
CJK paragraphs took about 11 to 19 µs afterwards, down from milliseconds. Egui rows
use an 800×600 scroll area, with the editor focused where input is involved; the
long paragraph repeats `café 👩‍💻 नमस्ते 🇺🇸 `, and the highlighted one adds
`match` to that phrase. After merging the ranges of batched edits, frames with
1, 2, 4, or 8 edits at 100,000 paragraphs measured about 35 to 42 µs.

Some costs remain or grew. Missing queries that wrap through 100,000 short
paragraphs took 2 to 4% longer. Self-overlapping queries such as `test` still scan
their paragraph, about 0.27 ms per press in the 1.1 MB paragraph. Whole-word
presses in text without ASCII spaces, such as unspaced Japanese, still segment
from the paragraph start, about 7.5 ms near the end of a 1 MB paragraph. The
first preedit frame and the commit frame still copy the document, about 2.9 and
2.3 ms at 100,000 paragraphs. After a change in paragraph count, the first egui
accessibility action builds its run-location index, about 0.35 ms at 10,000
paragraphs and 10 ms at 100,000, instead of every structural frame paying for
it. Enter in a fully numbered list still renumbers every later item.

The editing harness now measures lowercase whole-word navigation in 1.1 MB
Latin, Cyrillic, Greek, and space-separated CJK paragraphs, and its sparse
replacement uses the default history limits. The rendering harness measures
frames of 1, 2, 4, or 8 typed characters followed by as many Backspaces at
10,000 and 100,000 paragraphs.

## October 21: egui 0.37 upgrade

The rendering harness was run three times each, alternating between `main`
(egui 0.36.2, commit `ed2be4e`) and the egui 0.37.0 upgrade, with Rust 1.99.1,
separate target directories, and an 8-thread Linux x86_64 machine running other
work. The table lists medians in microseconds. egui 0.37 shapes text with
HarfRust, and the upgrade also divides ligature widths among their letters.

| Workload | egui 0.36 | egui 0.37 |
| --- | ---: | ---: |
| 10,000 paragraphs, idle frame | 10.05 | 10.76 |
| 10,000 paragraphs, local edit + frame | 24.89 | 22.46 |
| 10,000 paragraphs, preedit update + frame | 104.44 | 85.45 |
| 100,000 paragraphs, 8-edit frame | 36.50 | 30.65 |
| 10,000 paragraphs, accessible local edit + frame | 16,305.91 | 17,645.04 |
| Long Unicode preedit, text update + frame | 42,433.25 | 15,889.92 |
| 100 paragraphs, initial frame | 2,274.50 | 1,846.38 |
| 10,000 paragraphs, initial frame | 126,771.29 | 100,387.02 |
| 10,000 paragraphs, width invalidation + frame | 140,562.74 | 105,419.03 |

Idle and retained frames took 2 to 8% longer, about 0.3 to 0.7 µs. Edits, paragraph
splits, and multi-edit frames were 3 to 16% faster, initial layout and invalidation
5 to 46% faster, and accessible edits 4 to 8% slower.

The harness text has no ligatures, so a separate probe measured them with
egui's default font. Each of 10,000 distinct paragraphs read `Paragraph N:
office files flow affix, different effort`, and a 72 KB paragraph repeated
`office files flow affix `. Each figure is the middle of three runs.

| Workload | egui 0.36 | egui 0.37, egui's ligature geometry | egui 0.37, divided ligatures |
| --- | ---: | ---: | ---: |
| 10,000 ligature paragraphs, initial frame | 99.5 ms | 98.1 ms | 115.1 ms |
| 72 KB ligature paragraph, local edit + frame | 7.3 ms | 8.3 ms | 9.8 ms |

Dividing ligatures costs about 1.5 µs per paragraph that contains one. About
three quarters of that copies the row's glyphs and mesh, because egui's galley
cache shares the galley. Paragraphs without ligatures keep egui's galley.

## Word selection coverage

Double-click word selection shares the Unicode-safe segmentation restart used
by whole-word search. Local queries start at a preceding safe space instead
of segmenting every word from the paragraph start. A scan exceeding 4 KiB
builds an index only when it traverses at least half the paragraph; this avoids
indexing a large untouched prefix or suffix for a local selection. Selecting
a very long word can also build the cache, even at the word's beginning.

The index preserves forward Unicode segmentation and stores boundary bits in
nonempty 64-byte blocks. On a 64-bit target each retained block uses 16 bytes;
dense punctuation needs about one quarter of the text size, and a single long
word needs only its endpoint blocks. The first indexed selection still scans
the paragraph and allocates. Later queries use binary search and bit lookup.
Formatting-only copies share the cache, text edits invalidate it, and undo
can restore the original cached paragraph.

The editing harness covers warm selection in short and long English, Cyrillic,
space-separated Chinese, and unspaced Chinese paragraphs. Cold queries near
the start and end of large CJK and punctuation paragraphs expose construction
costs; an edit/select/undo workload measures rebuilding. Timings include
Unicode position validation. Differential tests compare cached and uncached
selections against full forward segmentation, including soft breaks, emoji,
combining marks, and grapheme expansion. These paths do not promise constant
time for every script or paragraph shape.

## November 12: stationary link hover and nearby ASCII whole-word matches

The rendering harness now measures stationary hover over both linked and
unlinked rows with 1,000, 16,000, and 64,000 styled spans. A retained hover result
avoids repeating glyph hit-testing at an unchanged document-relative pointer
position. Content, appearance, font, and scale changes invalidate the result;
scrolling changes the pointer's document-relative coordinates. Moving the
pointer still performs hit-testing, so this change targets idle hover cost.

The editing harness adds whole-word next/previous searches near the end of
paragraphs containing 100, 100,000, and 1,000,000 ASCII punctuation pairs.
Search checks locally decidable ASCII boundaries before finding a Unicode
segmentation restart. This removes the unrelated prefix scan from these nearby
matches. Candidates needing Unicode context still use the existing safe restart
and forward word segmentation; unspaced non-ASCII text may still require a long
scan. Regression coverage checks the transition from ASCII decisions to Unicode
context in the same matcher.

Quick runs passed for both workloads. Initial before/after timings were taken
while other validation jobs compiled, so they are not recorded as stable timing
baselines here.

## November 12 continuation: Unicode navigation and retained geometry

Nearby whole-word navigation now shares the compact word-boundary index used
by word selection. It builds that index only when the Unicode context scan
exceeds 4 KiB and covers at least half the paragraph. ASCII decisions and short
local scans still avoid it. Formatting changes share the index; text changes
invalidate it, and undo can restore an indexed paragraph. Single-paragraph
full searches retain their streaming scan. Short multiline searches can reuse
the index for expensive boundary checks at their edges.

The following optimized probes ran on Apple Silicon with Rust 1.99.1. Search
figures are medians from three alternating before/after runs of the same probe,
with separate fresh editors for each direction and 200 repeated queries in the
600 KB cases. Queries are case-sensitive whole-word searches without wrapping;
each timed call resets the caret three repeated units before the paragraph end.
Values are microseconds per query; the first query is separate.

| Whole-word navigation near the end | Before | After |
| --- | ---: | ---: |
| 600 KB unspaced CJK, repeated next | 1,916.023 | 0.158 |
| 600 KB unspaced CJK, repeated previous | 1,917.069 | 0.170 |
| 600 KB emoji/punctuation, repeated next | 3,391.779 | 0.168 |
| 600 KB emoji/punctuation, repeated previous | 3,372.009 | 0.163 |
| CJK, first next query | 1,988.166 | 2,066.750 |
| CJK, first previous query | 1,909.208 | 2,089.291 |
| ASCII punctuation control, repeated next | 0.069 | 0.073 |
| Spaced Cyrillic control, repeated previous | 3.177 | 3.007 |

The initial expensive query pays for construction and retained memory. Dense
boundaries use about one quarter of the text's byte length on a 64-bit target;
a single long word needs only its endpoint blocks. Rejecting many candidate
matches throughout one huge word can still require a backward scan. These
results do not imply constant-time search for every query distribution.

The renderer also retains local caret, selection, and IME-start rectangles
while layout identity, positions, wrap affinity, and width are unchanged.
Each frame still translates them into the current widget coordinates, so
scrolling and movement do not reuse an old screen position. The probe uses one
paragraph of `x` followed by U+2028 repeatedly, a fixed 800-by-600 viewport,
500 warmed frames per sample, and three alternating executable runs.

| Retained frame | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 50,000 soft-break lines, end caret | 27.181 | 3.096 |
| 50,000 soft-break lines, full selection | 51.904 | 3.863 |
| 250,000 soft-break lines, end caret | 121.565 | 3.214 |
| 250,000 soft-break lines, full selection | 242.272 | 4.019 |
| 250,000 soft-break lines, start caret control | 3.083 | 3.151 |

This removes repeated cursor-row scans from unchanged frames; it does not
eliminate layout costs or every navigation and styled-selection paint cost.
The benchmark harness includes retained geometry cases and repeated/moving
paragraph-kind summaries. The latter cache is keyed by document content and
covered paragraphs, with a direct single-paragraph path. The native menu uses
it to report mixed block selections. Probe sources, binary hashes, alternating
samples, and Unicode search provenance are retained locally under
`target/local-followup-20261112/`.

## November 12 continuation: selections over styled backgrounds

Inline fills and code backgrounds require selection and search layers inside
the text mesh, after those backgrounds and before the glyphs. Preparing those
layers previously copied the paragraph's entire row vector on every frame,
including hidden rows. The paint cache now retains one prepared galley per
visible source, keyed by its ordered local background rectangles and colors.
Unchanged frames reuse it. Atlas recreation discards the prepared variants;
the glyph metadata and layer order remain intact.

These optimized headless probes used Rust 1.99.1 on Apple Silicon. Both versions
include the retained geometry cache measured above. One paragraph repeats
`x` followed by U+2028, the styled case applies code formatting, and an
800-by-600 viewport shows the document in a vertical scroll area. Each sample
averages 500 warmed frames. The table gives medians from three alternating
before/after executable runs; the unselected caret control is sampled twice
per run. Compilation was paused during measurement.

| Retained frame | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 5,000 styled soft-break lines, full selection | 25.190 | 3.202 |
| 50,000 styled soft-break lines, full selection | 176.443 | 3.337 |
| 250,000 styled soft-break lines, full selection | 849.156 | 3.427 |
| 250,000 styled soft-break lines, end caret control | 2.994 | 3.015 |
| 250,000 plain soft-break lines, full selection control | 3.922 | 3.799 |

This measures egui frame construction, excluding tessellation, GPU submission,
and native interaction. Changing the visible styled rectangles still copies
the row vector and affected meshes; the cache retains that extra row vector
until its source leaves the visible paint cache. Its memory cost therefore
scales with the paragraph's total row count. Plain rows keep their existing
paint path. The rendering harness includes the styled full-selection case;
probe sources, preserved binaries, SHA-256 manifests, and raw samples are in
`target/styled-paint-20261112/`.

## November 12 continuation: indexed visual navigation

Cursor-to-row conversion now binary-searches retained scalar offsets shared by
navigation and painting. Within a paragraph, ArrowUp/Down, Home/End, caret
geometry, and grapheme snapping no longer scan all preceding rows. Differential
tests compare both cursor positions and wrap affinity with egui's existing
behavior, including empty rows, newlines, ligatures, and out-of-range cursors.

Optimized headless probes ran on Apple Silicon with Rust 1.99.1 and the same
feature-unified dependency binaries before and after. Each frame delivers
ArrowUp then ArrowDown, ending at the original caret, so retained geometry and
paint caches hit in both versions. The 800-by-600 scroll viewport contains one
paragraph of repeated `x` plus U+2028, or wrapped ASCII from repeated `word `.
Values are medians of three alternating executable runs, each averaging 300
warmed frames. No competing compilation or measurement ran during the samples.

| Frame workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 1,000 soft-break lines, bottom up/down | 6.011 | 3.204 |
| 10,000 soft-break lines, bottom up/down | 32.262 | 3.536 |
| 100,000 soft-break lines, bottom up/down | 287.422 | 3.719 |
| 1,000,000 wrapped ASCII characters, bottom up/down | 42.932 | 3.644 |
| 100,000 soft-break lines, near-start up/down control | 3.573 | 3.666 |
| 1,000,000 wrapped ASCII characters, idle control | 3.295 | 3.165 |

The index moves work into initial layout and retains offsets for offscreen
multirow paragraphs too. On a 64-bit target it adds 16 bytes to each paragraph
layout; a multirow layout also owns an Arc allocation with `(rows + 1)` eight-byte
offsets. Single-row layouts allocate no array. Reusing a source layout shares
its existing index; separately shaped identical paragraphs can own separate
arrays even when egui shares their galley. Painting no longer keeps its own
visible-source offset array.

Separate process controls measured the first egui frame, including font
initialization, and then 500 warmed idle frames. Each row is the median of
three alternating before/after runs; all use the same viewport, an unfocused
editor, and inactive accessibility. Wrapped paragraphs contain 80 repetitions
of `word ` and occupy four rows; the unique case adds a numbered prefix.

| Control | First frame before/after (ms) | Idle before/after (µs) |
| --- | ---: | ---: |
| 10,000 unique single-row paragraphs | 52.841 / 53.555 | 4.409 / 4.515 |
| 10,000 identical wrapped paragraphs | 11.667 / 12.269 | 3.175 / 3.173 |
| 1,000 unique wrapped paragraphs | 37.944 / 38.321 | 3.382 / 3.298 |

The repeated wrapped control's median process peak RSS was 25.1 MB before and
26.2 MB after. RSS includes allocator and runtime effects; small differences
are not precise allocation measurements. These probes measure frame construction,
not native keyboard latency, tessellation, or GPU rendering. Pointer hit-tests,
page targets, and cross-paragraph destinations still use egui's row scans, and
column selection can scan glyphs within a row. Sources, preserved binaries,
hashes, raw samples, and methodology are in `target/continuation-20261112/adapter/`
and `target/continuation-20261112/controls/`.

## November 12 continuation: indexed pointer and page targets

Pointer clicks and drags, PageUp/PageDown, cross-paragraph destinations, and
moving link hover now locate rows through the existing galley's bounds. Layout
construction checks that both upper and lower bounds are finite and ordered;
unusual geometry retains the original linear lookup. The indexed path preserves
egui's five-point outer margin, first containing row, and earliest equal-distance
candidate, including floating-point distance plateaus. Cursor hits include both
row edges; hover excludes the bottom edge. Glyph-x searches remain unchanged.
An independent differential probe checked 1,972,593 cursor comparisons, including
wrap affinity, plus hover-row comparisons across gaps, overlaps, zero heights,
NaNs, infinities, and extreme coordinates, without a mismatch.

Both optimized versions include the preceding scalar-row index. These headless
probes ran on Apple Silicon with Rust 1.99.1, identical probe sources, and the
same all-features rendering-benchmark dependency graph; the egui dependency
binary was byte-identical. One paragraph repeats `x` plus U+2028, or wrapped
ASCII from repeated `word `, in an 800-by-600 scroll viewport. The hover probe
links the whole paragraph and alternates the pointer between two adjacent x
coordinates near the bottom of the scrolled document. Every measured frame
asserts the pointing-hand cursor. Stationary hover and hover near the paragraph
start are controls. Page samples deliver PageUp then PageDown and assert that
the final caret and stored paragraph text remain unchanged.

Values are medians from three alternating before/after executable runs, each
averaging 300 warmed frames. The 24 processes ran sequentially, in before/after,
after/before, before/after order, with all implementation agents explicitly
holding compilation, tests, and other measurements. Earlier samples without
that confirmed hold remain separate diagnostics and are excluded here.

| Frame workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| 10,000 soft-break lines, moving bottom hover | 8.935 | 3.798 |
| 100,000 soft-break lines, moving bottom hover | 51.420 | 3.901 |
| 1,000,000 wrapped ASCII characters, moving bottom hover | 14.167 | 3.858 |
| 100,000 soft-break lines, PageUp/PageDown | 208.903 | 3.863 |
| 1,000,000 wrapped ASCII characters, PageUp/PageDown | 3,184.645 | 3.626 |
| 100,000 soft-break lines, stationary bottom hover control | 3.706 | 3.752 |
| 1,000,000 wrapped ASCII characters, moving top hover control | 3.616 | 3.961 |
| 1,000,000 wrapped ASCII characters, idle control | 2.981 | 3.084 |

The old position lookup called `Row::char_at` again for each preceding row that
improved its vertical-distance estimate. Selecting the row first avoids those
repeated glyph scans, which explains the larger gain in the wrapped page case.
A column search can still scan glyphs within the chosen row; the results do not
imply constant-time interaction with arbitrarily long single visual lines.

The geometry-order flag adds eight bytes per retained paragraph layout after
padding on a 64-bit target, bringing the row index's fixed size to 24 bytes.
Validation runs during index construction and retains no coordinate array.
The existing multirow scalar-offset arrays and allocation-free single-row
representation otherwise remain unchanged.

Separate controls measured the first egui frame, including font initialization,
and 500 warmed idle frames in fresh processes. Editors were unfocused, with
default styling and inactive accessibility. Wrapped paragraphs contain 80
repetitions of `word ` and occupy four rows; unique cases add numbered prefixes.
The following medians use three alternating runs in a separately confirmed
quiet window. Peak RSS comes from `/usr/bin/time -l`; MB here means 1,000,000 bytes.

| Control | First frame before/after (ms) | Idle before/after (µs) | Peak RSS before/after (MB) |
| --- | ---: | ---: | ---: |
| 10,000 unique single-row paragraphs | 52.162 / 51.807 | 4.180 / 4.300 | 118.784 / 118.276 |
| 10,000 identical wrapped paragraphs | 12.052 / 12.023 | 3.185 / 3.157 | 21.643 / 21.758 |
| 1,000 unique wrapped paragraphs | 38.460 / 38.094 | 3.331 / 3.335 | 101.351 / 100.958 |

These controls show similar cold and idle costs. RSS includes allocator and
runtime variation, so small changes, including apparent decreases, do not
measure the fixed index cost precisely. All results concern egui frame
construction, excluding native input latency, tessellation, and GPU rendering.
The rendering harness now includes page pairs and moving link hover. Sources,
preserved binaries, SHA-256 manifests, raw samples, quiet-window records, and
the independent oracle are retained under `target/pointer-followup-20261112/`;
the control medians are in `controls/results.json` within that directory.

## November 13: linked undo history accounting

History accounting now traverses borrowed links instead of allocating temporary
address lists for the changed paragraph and its neighbors. Equal-length edits
check their shared neighbor once, and a fully shared prefix returns immediately.
Link targets are still charged by allocation identity, with repeated references
charged once and targets shared with neighboring history paragraphs excluded.

The new `linked_history()` workload in `benches/editing.rs` uses a single ASCII
paragraph with alternating bold/italic spans, all sharing one link. Each timed
operation underlines one middle character or gives it a new link, then undoes
the change. Snapshot equality is checked outside timing. These are medians of
three alternating baseline/current runs, each averaging 1,000 operations, on
Apple Silicon macOS with Rust 1.100.0, the `egui` feature, locked dependencies,
and Cargo's default release profile. The baseline is `3ce847c`; both versions
use identical focused harnesses and separate build directories. No other agent
builds, tests, or benchmarks ran during measurement.

| Styled linked spans | Operation | Before (µs) | After (µs) |
| ---: | --- | ---: | ---: |
| 100 | Format + undo | 2.60 | 1.04 |
| 100 | Change link + undo | 5.28 | 2.52 |
| 10,000 | Format + undo | 170.62 | 90.75 |
| 10,000 | Change link + undo | 419.16 | 223.97 |

Unlinked controls remained similar: short insert/undo samples across 100 to
100,000 paragraphs measured 0.32 to 0.34 µs, and local formatting/undo in 10,000
unlinked spans measured 20.35 µs before and 20.29 µs after. Sub-microsecond
formatting controls varied by hundredths of a microsecond. These averages are
workload-specific, not confidence intervals or native input-latency measurements.
Linked accounting still scales with the affected paragraph's formatting spans.

The focused harness, source snapshots, binaries, raw samples, SHA-256 hashes,
and final medians are retained under `target/cleanup-20261113/`; see
`editing-final-probe.rs`, `measure-final.py`, `final-sha256.json`, and
`final-results.json`. The regular editing benchmark also runs the new workload.

## November 13 continuation: rich slices and Unicode joins

Partial rich copies and standalone paragraph-split edges now build immutable text
directly from validated slices. They clip and rebase existing formatting spans,
avoiding a temporary text buffer and redundant grapheme validation. Complete
paragraph copies still share their source paragraph, and partial copies build
fresh navigation indexes only when queried.

When edits join Unicode scalars into one grapheme, formatting normalization now
rounds span ends to grapheme boundaries instead of processing every grapheme in
the paragraph. The first scalar still supplies each resulting grapheme's style
and link. Local queries use the existing bounded context window; if more context
is required, one forward segmentation iterator, started at the last confirmed
boundary, handles all remaining span ends.
This retains linear worst-case segmentation for long contextual sequences.

These measurements compare the preceding linked-history improvement with this
continuation, using identical focused harnesses, locked dependencies, the `egui`
feature, separate build directories, and Cargo's default release profile on
Apple Silicon macOS with Rust 1.100.0. Values are medians of three alternating
baseline/current runs, with no concurrent agent builds, tests, or benchmarks.

The slice workload repeats `café 👩‍💻 ` in alternating bold/italic spans. Partial
copy omits the first and last ASCII character; splitting divides a middle span
after its first character and undoes the split. Each run averages 200 operations.

| Unicode styled spans | Operation | Before (µs) | After (µs) |
| ---: | --- | ---: | ---: |
| 100 | Partial rich copy | 1.25 | 0.36 |
| 100 | Split + undo | 1.67 | 0.77 |
| 10,000 | Partial rich copy | 106.52 | 22.84 |
| 10,000 | Split + undo | 110.97 | 22.88 |

The join workload inserts a combining acute accent after `e`, or a ZWJ between
`👩` and `💻`, with italic typing enabled to create a different raw formatting
span. Each side of the join contains the stated number of `word ` repetitions.
Every run averages 100 insert/undo pairs; setup checks that the joined cluster
retains its first scalar's unformatted style. The long case has about 1 MB of text.

| Padding words per side | Insertion + undo | Before (µs) | After (µs) |
| ---: | --- | ---: | ---: |
| 100 | Combining mark | 13.03 | 0.50 |
| 100 | Emoji joiner | 13.34 | 0.54 |
| 100,000 | Combining mark | 12,500.13 | 30.06 |
| 100,000 | Emoji joiner | 12,431.37 | 29.86 |

Whole-paragraph rich-copy controls measured about 0.03 µs in both versions, and
the long regional-indicator edit control measured 168.68 / 169.62 µs. Ordinary
long Unicode insertion measured 14.36 / 11.09 µs. Formatting controls were broadly
similar; the unchanged-formatting scan over 10,000 spans measured 14.60 / 15.61 µs.
Samples include allocator and process variation; these averages are not confidence
intervals or native input-latency measurements. Edits still copy affected text,
and slicing still copies the selected text and formatting spans.

Regression tests compare normalization against complete Unicode segmentation,
including combining marks, emoji, flags, Indic conjuncts, Hangul, long context,
and EOF joins. Slice and split tests cover styles, links, paragraph kinds,
rebased navigation, native round trips, and undo/redo. Sources, focused harness,
binaries, raw samples, hashes, and medians are retained in
`target/continuation-20261113/` (`editing-probe.rs`, `measure.py`, `sha256.json`,
and `results.json`). Both new workloads also run in the regular editing harness.

## November 13 continuation: selected replacement and clipboard copies

`replace_selected_match` now compares the normalized query with the selected
paragraph slices before looking outside the selection. Mismatches return
immediately; an exact match with a nonoverlapping query needs only whole-word
endpoint checks, when enabled. Overlapping queries retain the original forward
match-stream check. Selections that differ from the query only in ASCII case
match without scalar-by-scalar lowercase mapping; other comparisons preserve
lowercase expansions and final-sigma folding. The
preflight preserves soft breaks and performs no selected-text allocation.

The new `selected_replacement()` workload was measured against the preceding
rich-slice/Unicode-join source, with identical focused harnesses and locked
dependencies, the `egui` feature, separate build directories, and Cargo's default
release profile on Apple Silicon macOS with Rust 1.100.0. Values are medians of
three alternating baseline/current runs without concurrent agent builds or tests.

Rejection cases select `other` or its first three letters before 100,000
repetitions of `café 👩‍💻 ` and later occurrences of the queries. They attempt
literal/lowercase `match`, or overlapping lowercase `ana`, 100 times per run.
Successful cases replace selected text with itself to avoid history while
including replacement overhead. The multiline selection contains 21 paragraphs
after 100,000 unrelated paragraphs; the ASCII selection is 100,000 capital `A`s
between unique delimiters, searched in lowercase. Each averages 100 operations.

| Selected replacement workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Literal mismatch before long Unicode suffix | 134.72 | <0.1 |
| Lowercase mismatch before long Unicode suffix | 4,000.23 | <0.1 |
| Overlapping-query mismatch before long Unicode suffix | 5,301.35 | <0.1 |
| Selected multiline match after 100,000 paragraphs | 416.67 | 2.46 |
| Selected ASCII match in an ASCII paragraph | 316.95 | 34.19 |
| Selected ASCII match before an unselected Unicode suffix | 361.42 | 34.66 |

An excluded overlapping `ana` selection in `banana` measured 0.05 µs in both
versions. Existing find-navigation controls stayed around 0.15 to 0.21 µs. The
sub-microsecond rejection values are near the harness's measurement floor;
they show that unrelated suffixes are no longer scanned, not precise latency
ratios. Whole-word context and overlapping-query membership may still require
work outside the selection. Differential tests compare every valid selection
with the full match stream across Unicode, newline, whole-word, and overlap cases.

The native host also moves the publication item through the pipe worker and
returns it for verification, removing clones of its plain text, HTML, and rich
bytes. A fake-helper regression verifies that all three allocation addresses and
contents survive acknowledgment, with malformed replies and blocked-pipe timeout
cleanup covered separately.

macOS HTML wrapping now streams quote styling into the final document string.
An isolated probe uses the actual before/after wrapper functions with precomputed
HTML; both include cloning that input, but exclude library HTML export, process
startup, AppKit import, and system clipboard operations. Each large sample uses
100,000 repeated units and 20 iterations per run, again with three alternating
runs. Body units contain one paragraph, quote units one single-paragraph quote,
and mixed units a body paragraph followed by a two-paragraph quote.

| HTML wrapping workload | Before (µs) | After (µs) |
| --- | ---: | ---: |
| Body units | 455.59 | 294.12 |
| Quote units | 15,393.34 | 7,728.50 |
| Mixed units | 19,265.82 | 11,537.50 |

These are elapsed-time averages without confidence intervals, and do not measure
native clipboard latency. Exact-output tests preserve the wrapper, quote styles,
escaping, empty paragraphs, and soft breaks. Source snapshots, focused search
harness, wrapper probe, binaries, hashes, and raw samples are retained under
`target/clipboard-search-20261113/`; see `editing-probe.rs`, `measure.py`,
`results.json`, `sha256.json`, `native-html-probe.rs`, and
`native-html-results.txt`. The regular editing harness runs the new search cases.

## Saved-state checks and Unicode whole-word search, 2026-11-19

Local release builds on x86-64 Linux used Rust 1.100.0 and compared this
revision with `fa483da`. The figures below are thread CPU time per operation.
Document construction and initial save-point setup were outside the timed loops.

| Operation | Before | After |
| --- | ---: | ---: |
| Edit and undo in the first of 100,001 paragraphs, checking saved state after each command | 47.3 to 47.4 µs | 0.40 to 0.42 µs |
| Same cycle in the middle paragraph | 69.7 to 72.0 µs | 0.40 to 0.44 µs |
| Same cycle in the last paragraph | 94.2 to 96.2 µs | 0.39 µs |
| Find three whole-word matches across two 490 KB gaps | 8.42 ms | 0.296 ms |

The editing fixture repeats `abc\n` 100,000 times. Each timing averages 2,000
cycles of inserting one byte, reading `is_modified()`, undoing, and reading it
again. The ranges cover two alternating runs per build. Changes spread across the
document can still make the first saved-state check visit all paragraphs.

The case-sensitive search fixture uses `δ` between stretches of `世界 `
repeated 70,000 times. Each build ran three times, alternating with the other
build, with 25 searches per run. The table gives the median of the run averages.
Scripts without a safe word-boundary restart can still require segmentation
through the intervening text. A separate allocation count for the same search
fell from 19 allocation or reallocation requests (largest 4 MiB) to a single
128-byte allocation for the returned ranges. The editing benchmark includes
both workloads.

For direct AccessKit publication, replacing only the first and last paragraphs
around 10,000 untouched paragraphs reduced the tree update from 20,005 nodes
to five. With a replacement that inserted a line at both matches, the update
fell from 20,009 nodes to nine. A previously published text position in the
middle resolved to the same text after both replacements, undo, and redo.

A separate release-mode probe compared two implementations of the new
accessible list grouping. It retained one open bullet list at each of the 256
indentation levels, then appended 100,000 items at the deepest level.
Replacing a scan of all open levels with a stack reduced the grouping pass
from 10.50 to 10.53 ms down to 0.209 to 0.210 ms. A flat 100,000-item list took
0.205 to 0.207 ms, down from 0.246 ms. Each sample averaged eight passes. A
million-paragraph mix of indentations, restarts, headings, and ordinary text
produced identical group ranges, positions, and sizes in both implementations.

## Native rich paste, 2026-11-19

A release-mode Linux probe exercised the native example's clipboard validation
and paste capture on a roughly 4 MiB fragment spanning 4,097 paragraphs.
For a matching event, allocation requests totaled 5,111,928 bytes per capture,
down from 17,723,512, and CPU time fell from 4.72 ms to 3.01 ms. A paste event
whose text differed from the native item's text allocated zero bytes during
capture, down from 13,525,112. These measurements exclude moving the item
through the system clipboard.

## Link lookup in unlinked Unicode text, 2026-11-19

A first call to `Document::link_at` or `link_range_at` in the middle of
10,000 flag emoji previously built the paragraph's grapheme index to resolve
the regional-indicator boundary. Both calls now return as soon as they see
that the text has no link. This also applies when the final character of the
paragraph has a link.

On x86-64 Linux with Rust 1.100.0 in release mode, the four combinations of
API and linked or unlinked suffix took 0.30 to 0.42 ms per lookup before the
change. All four measured below 0.1 µs afterward, near the timer's resolution.
Each of three paired runs constructed 100 fresh documents per case and timed
only the lookup. A regression also checks that the grapheme index stays
unallocated after these queries.

For the optional AT-SPI patches, a separate in-process release probe used
10,000 paragraphs with one link and two text runs per paragraph. Building the
index on the first link-count request took a median 6.18 ms across five runs.
Reading a link by index, checking its two endpoints, and querying one linked
and one unlinked offset took a median 1.64 µs for all five calls together,
averaged over 10,000 links in shuffled order. These timings exclude D-Bus
transport. The backend rebuilds its index on demand after a tree update.

## Word deletion and long multiline search, 2026-11-19

These release-mode measurements used Rust 1.100.0 on x86-64 Linux. Starting
halfway through one paragraph, each editing run deleted 100 words in one
direction and retained undo history. The table shows median time per deletion
across three paired runs. Allocation counts include requested allocations
and reallocations during editing and exclude setup.

| Paragraph | Direction | Before (µs) | After (µs) | Requested bytes per operation, before to after |
| --- | --- | ---: | ---: | ---: |
| 170 KB ASCII | Backward | 724 | 46 | 3.08 MB to 0.34 MB |
| 170 KB ASCII | Forward | 740 | 37 | 3.08 MB to 0.34 MB |
| 270 KB Greek and CJK with combining marks | Backward | 3,113 | 75 | 3.44 MB to 0.54 MB |
| 270 KB Greek and CJK with combining marks | Forward | 3,106 | 42 | 3.44 MB to 0.54 MB |

Each paragraph contained 10,000 repetitions of a short phrase with spaces.
Resolving a nearby word boundary avoids retaining a full word index in
each undo snapshot. A cached index or text that needs wider Unicode context
uses the full-paragraph navigation path.

For search, the query covered 22 lines and the first match ended just before
a long paragraph containing 110,000 repetitions of accented text and emoji.
The table shows medians of five paired runs pinned to one core, with 20
whole-word searches per workload per run. Find-next includes resetting the
selection. The case-insensitive query also matched the Kelvin sign to ASCII
`k`.

| Search | Case | Before (µs) | After (µs) |
| --- | --- | ---: | ---: |
| Find-next at the start of the document | Sensitive | 138.90 | 0.75 |
| Find-next at the start of the document | Insensitive | 9,648.87 | 1.01 |
| Query has more lines than the document | Insensitive | 4,896.01 | 0.22 |
| Repetitive 16,000-paragraph miss | Sensitive | 86.41 | 91.52 |
| Repetitive 16,000-paragraph miss | Insensitive | 98.60 | 86.02 |

The repetitive control uses a query of about 4,000 short lines. It exercises
the prefix table through repeated partial matches. Short queries (up to 16
lines) continue to use direct paragraph comparisons.

A second comparison measured Find Next and Find Previous with the caret
between two 22-line matches after 100,000 unrelated paragraphs. The query
used case-insensitive whole-word matching and could match a suffix of its
first paragraph and a prefix of its last. Five paired runs used one pinned
CPU core, alternating which build ran first. The table gives
the median time per command, including caret reset. Each run used 100 nearby
lookups or 40 full scans for the repetitive miss.

| Search | Forward scan from document start (µs) | Directional search (µs) |
| --- | ---: | ---: |
| Find Next near the caret | 576.28 | 0.83 |
| Find Previous near the caret | 566.30 | 0.72 |
| Find Next, repetitive 16,000-paragraph miss | 91.17 | 96.98 |
| Find Previous, repetitive 16,000-paragraph miss | 93.04 | 96.09 |

The miss used about 4,000 query lines with repeated middle paragraphs and no
complete match. For correctness, 50,000 comparisons on 2,500 generated
documents checked matches and navigation against a flattened Unicode reference.
They covered both directions, wrapping, partial edge lines, overlapping
occurrences, and lowercase expansions. A regression also checks that finding
a nearby match leaves an earlier paragraph's word-boundary index unallocated.

## Browser pointer input, 2026-11-19

Headless Chromium 157 on Linux compared the web profile at `5efc65d` with
the mixed-device correction. Both WebAssembly fixtures used the same
packaged editor, Rust 1.100 release profile and SwiftShader renderer.
After two warm-ups, ten paired rounds alternated the builds. Each build
received 480 trusted mouse moves per case. The browser trace measured
renderer-thread CPU time for each pointer move and its compatibility mouse
event together. Selection, button states and event counts matched.

| Browser configuration | Gesture | Median paired change per move (µs) | 95% bootstrap interval (µs) |
| --- | --- | ---: | ---: |
| Desktop | Hover | +1.8 | −4.2 to +14.4 |
| Desktop | Drag | −20.2 | −26.6 to −15.4 |
| Touch-capable | Hover | +6.8 | −21.4 to +14.0 |
| Touch-capable | Drag | −6.9 | −17.8 to +1.0 |

All ten optimized desktop-drag rounds used less CPU with the correction.
All four confidence intervals for the change in event delivery interval
included zero. The generated WebAssembly grew by 4,158 bytes to 5,665,295.
A separate development-profile run found 7.5 µs more CPU time per move in
touch-capable hover (95% interval +2.4 to +25.1 µs). These measurements
cover event dispatch and input handling.

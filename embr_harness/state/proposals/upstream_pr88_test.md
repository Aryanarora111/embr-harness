# Proposal for upstream PR #88 (not sent)

`tests/test_heat_track.py::test_the_histogram_finds_the_hidden_spot` fails at head `96b38fe4` with `69.891 >= 70.0`.
The mission is right and the test reads the wrong frame. Reproduced with MuJoCo 3.17.0:

- frame on which the mission switched APPROACH to SAMPLE (t = 51.64 s): probe 70.119 C
- snapshot one control tick later, which the test reads: 69.891 C (the rover still coasts)

`upstream_pr88_transition_frame.patch` records the reading each decision was made on and asserts that one. The 70 C
threshold is unchanged. With the patch the test passes. Nothing was pushed or commented upstream.

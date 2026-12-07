# UTLE status

**2026-12-07 · Development line `utle-development` · upstream baseline `209fc24`**

Evidence: owner-supplied working-tree archive and terminal outputs through TEST O. Git metadata was excluded from the archive; current HEAD, dirty state, remote synchronization and tag existence were not independently checked. TEST P has been proposed, not reported complete.

| Capability | State |
|---|---|
| Isolated Small/Medium CUDA FP16 servers | Validated previously; 9090/9091 loopback |
| Progressive V5 presentation | Implemented, user-validated golden reference |
| System monitor capture | Implemented, TEST L passed |
| Paced PCM WAV + JSONL | Implemented, TEST M and O passed; M lacked clean end and was short of later full WAV duration |
| Offline SRT evaluator | Implemented; TEST N reproduced score 82.4345 |
| Sequential grid search | Implemented; O1 and all six TEST O configurations ranked |
| Small threshold 3 | Experimental leading candidate; not promoted |
| Semantic metric, visible coverage, statistical aggregation, adaptive optimizer | Planned |
| Greek production validation, floating GUI, independent target languages | Planned |

## Latest verified outcomes

Owner ran 82 presentation tests plus 5 audio tests plus 4 evaluation tests: **91/91 passed**. Initial benchmark failed all six trials because `LD_LIBRARY_PATH` lacked the locally installed PortAudio directory. Exporting the path fixed PyAudio; O1 subsequently completed (81.6775 reward). TEST O ranked all six configurations successfully. See [Benchmarks](BENCHMARKS.md#phase-ii-and-iii--december-7-2026).

## Known limitations / blockers

- No persistent automatic runtime preflight yet; initialize every fresh shell per [Environment](ENVIRONMENT.md). PyAudio is imported even for file/system input.
- WAV benchmark is sequential; current 3900 s server connection limit imposes a 3850 s runner cutoff. Long holdout needs aligned chunks or explicitly revised server configuration.
- Evaluator measures character n-gram similarity and temporal overlap, not semantic correctness, actual display or complete meaning coverage.
- Same configuration yields different streaming results across runs. One repeat cannot establish optimality.
- Redirected benchmark logs finalized text only, with zero terminal frames. Progressive history-only finals may have appeared as provisional text; visible coverage remains unknown.
- Normal WebSocket close code 1000 may be logged as ERROR; check clean end, full duration and exit status.
- Mic shutdown tail delivery, sustained 60-minute operation, GUI and production Greek remain unverified.

## Next actions

Run repeated Small thresholds 1,2,3,4,5,10 with the same development WAV; retain T10 as control. Aggregate mean, spread and failures by configuration, instrument visible presentation and test independent material before promotion. Keep golden immutable; no new model downloads without approval. See [Phase III](PHASE_III.md).

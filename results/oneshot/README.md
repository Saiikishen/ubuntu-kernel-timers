# Archived WSL2 one-shot measurements

[Reanalysis](report.md) · [Interactive report](report.html) · [Per-case diagnoses](report.json) · [Method and controls](../../ONE-SHOT.md)

These seven pairs used the original probe with **outer markers only**. Its host RAW upper bounds support all 108 passing waits. The 60 guest misses lack host lower bounds, so their independent timing and cause remain inconclusive. The report preserves the original guest verdicts.

| Captures | Guest observations | Host evidence |
| --- | --- | --- |
| 01, 02, 04, 06 | Default ticks. Stock missed 0/48 and custom missed 47/48. | KVM traces yielded a unique candidate for 90/96 waits. Among the 47 misses, 23 reconstructed delays became negative after subtracting estimated clock stretch. |
| 03, 05 | With `nohz=off`, both kernels passed all 24 waits each. | Clock samples and outer markers only, without KVM event tracing. |
| 07 | Default ticks. Stock missed 1/12 and custom missed 12/12. | Clock samples and outer markers only, without KVM event tracing. |

Each numbered directory contains two guests (`baseline` and `custom`) plus the host clock observer (`discipline`). The [boot table](boots.tsv) summarizes the [guest cases](cases.tsv). The [matched table](matched.tsv) pairs each clock and mode. Its overlap column refers to the outer markers. The [activity](activity/) and [original-binary](native/) controls were separate WSL2 experiments.

Run `python timerlab.py oneshot` from the checkout to replay these measurements into a new directory. Replaying cannot recover the missing inner markers. [Fresh captures](../../ONE-SHOT.md#capture-new-pairs) use the updated probe.

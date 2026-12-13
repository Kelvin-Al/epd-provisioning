# Original E3 operational failure — retained calibration only

Scientific verdict: **INCONCLUSIVE**. Job878880 failed after calibration because
the operator missed the unchanged180-second public forecast acknowledgement
deadline. **No heldout validation ran.** This late public projection receives no
prospective ACK and cannot establish a verified prediction, layout flip, service
gain, SLO result or complete Algorithm2 closed loop.

Original source: `4c23900c9bb8f5c859418c2a91dcb3064c6aa5c8`.
The failure, original forecast and all closed raw artifacts remain separate from
the fresh operational retry `e3-ackretry1`. The retry imports no original fitted
calibration observations. The original allocation's1350seconds×4GPUs=1.5GPUh are
fully charged inside the standing20GPUh ceiling, including wait and cleanup.

The exact private closed archive has233files/784662691raw bytes and SHA256
`9235e2a301f66fb7b03e1323e062cf7e2809979d321f791a7f5c0ddcff98270b`.
The [projection manifest](final/projection-manifest.json) lists every raw leaf,
original SHA/size and public disposition:154exact,40explicitly normalized,
39withheld. A public projection is not the complete exact raw archive. Raw hashes
are not changed to refer to normalized bytes. Withheld binary/private-source
leaves and their reasons remain listed. No manuscript, PDF or old PR is changed.

---
name: itrader-aitrader-service-was-disabled-not-enabled-at-boot
description: 2026-09-08: itrader's aitrader.service missed boot because it was DISABLED (Aug 22 stop used disable; Sep 4 restart used start). Re-enabled + ibgatew…
metadata:
  type: project
tags: [itrader, systemd, boot, enable]
---

# itrader aitrader.service did not start at boot (2026-09-08)

Symptom: clyde rebooted 2026-09-06 13:37; itrader's agent stayed down until the
owner started it by hand 2026-09-08 10:04.

Cause: `aitrader.service` was `disabled` (no symlink in
`~/.config/systemd/user/default.target.wants/`, dir mtime Aug 22 20:37 — the
deliberate Aug 22 stop was done with `disable`, and the Sep 4 resume used
`start`, not `enable --now`). Linger was on, all 10 timers + api/ui/ibgateway
were enabled — only the agent unit lacked a boot hook.

Fix (owner-directed this turn): `systemctl --user enable aitrader.service
ibgateway-ready.service` as itrader. `ibgateway-ready` had also been disabled;
it is pulled in by `Wants=` from aitrader/aitrader-api so it still ran, but its
[Install] intends WantedBy=default.target and install.sh's ENABLE list omits it —
enabling it explicitly is harmless and matches the unit's intent.

Installed units in ~itrader matched the repo `systemd/` byte-for-byte (no drift).

Lesson: after any deliberate `disable --now` shutdown, resuming must be
`enable --now`, not `start`. Check with
`systemctl --user is-enabled aitrader` — `is-active` alone hides this.

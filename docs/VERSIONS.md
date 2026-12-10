# Version index

The public repository began at 0.4.0. Earlier 0.1.0–0.3.0 prototypes were local archives and have no public commit mapping. Do not assign them synthetic Git tags.

| Version | Original commit | Summary |
| --- | --- | --- |
| 0.20.0 | [`6a0eff0`](https://github.com/Boubik/AirRepsFOTA/tree/6a0eff06dd6aa8e3d9fadd1e66c8fab97004e083) | Verified identity-sector benchmark and opt-in fast backup. |
| 0.19.0 | [`0f3ec7d`](https://github.com/Boubik/AirRepsFOTA/tree/0f3ec7d6c92d4551b3a2077c348d56f73bb909b3) | Sequential multi-page benchmark replies. |
| 0.18.0 | [`53179d4`](https://github.com/Boubik/AirRepsFOTA/tree/53179d428470ee5e4b49d01ac172ce2b6c6a2795) | Multi-page benchmark and connection optimization. |
| 0.17.0 | [`97df05f`](https://github.com/Boubik/AirRepsFOTA/tree/97df05f1e5286fee3c0827fb26745149b1a92fda) | Documentation and targeted scan. |
| 0.16.0 | [`e5d5b53`](https://github.com/Boubik/AirRepsFOTA/tree/e5d5b53ea6d460966aa7a2ef6b30676e5747421d) | Handle exact Bleak disconnected error; experimental battery role-0 probe and offline backup audit. |
| 0.15.0 | [`7fb2db7`](https://github.com/Boubik/AirRepsFOTA/tree/7fb2db70c66ea910cf183259df4b6805c76398c0) | Bounded same-link retry for exact initial identity relay NACK; case arrangement observations. |
| 0.14.0 | [`e0cf0bf`](https://github.com/Boubik/AirRepsFOTA/tree/e0cf0bf780416e2f407d5fd3ea2e08b71be10b26) | Two-check TWS readiness gate, check-only mode and bounded fresh-session retry for exact identity relay 0xff rejection. |
| 0.13.0 | [`e874d47`](https://github.com/Boubik/AirRepsFOTA/tree/e874d476ed2c214b7ab441ad20a7226f673d2f24) | Named diagnostic failures and explicit relay status codes; fail-closed validation. |
| 0.12.0 | [`ee108bb`](https://github.com/Boubik/AirRepsFOTA/tree/ee108bb33df706ed0e4388990f860526374d447d) | Three default connect attempts and reconnect sessions; scoped/full discovery alternation; Windows POSIX guard handling. |
| 0.11.0 | [`8152a67`](https://github.com/Boubik/AirRepsFOTA/tree/8152a67fd906baa48b53b53cd47655e24d892115) | Progress logging and opt-in .153 destination-section backup (501 additional 4 KiB blocks); preserved pilot checkpoints. |
| 0.10.0 | [`0cbe837`](https://github.com/Boubik/AirRepsFOTA/tree/0cbe837dc8f751b1d69c01b0c75d4987063c023e) | Guarded resume, bounded transport reconnects, POSIX output lock and macOS idle-sleep protection. |
| 0.9.0 | [`0cce4c5`](https://github.com/Boubik/AirRepsFOTA/tree/0cce4c55b1d37a45f21ebba83adc3387381a36d4) | Resumable 64 KiB range pilot with verified block checkpoints and live identity binding. |
| 0.8.0 | [`a530bb0`](https://github.com/Boubik/AirRepsFOTA/tree/a530bb0784fd25a8bcf16b6e0a9c6dd22a111698) | Two-pass 4 KiB identity-sector backup on both sides; local binary files and manifest. |
| 0.7.0 | [`772a0fa`](https://github.com/Boubik/AirRepsFOTA/tree/772a0fa3dd4d66cc76153a0170aeb84e7b1e15ee) | Partner flash page via TWS relay; exact ACK and nested response validation. |
| 0.6.0 | [`b530cde`](https://github.com/Boubik/AirRepsFOTA/tree/b530cde957d2a1a07f5f1a913fdf84dadadc56c2) | Fixed 256-byte Agent flash identity-page probe; two reads with address and identity checks. |
| 0.5.0 | [`20ed166`](https://github.com/Boubik/AirRepsFOTA/tree/20ed16619027494a8ca352d05c8b4c1ca193f724) | Offline TWS preflight: re-decode recorded replies, verify package/side mapping and candidate partition capacity and overlap. |
| 0.4.0 | [`d4ab2e3`](https://github.com/Boubik/AirRepsFOTA/tree/d4ab2e3dc665336d482c44fe1abce14fff0d0906) | First public snapshot: strict package parser, native BLE diagnostics, verified direct and relayed S505 identity/version/partition/state queries. |

Current development version: 0.21.0 (see the root VERSION file and changelog).

## Historical tags

The commit links above work whether or not Git tags have been published. The repository owner can create the historical lightweight tags locally using the script below. It checks each commit and refuses to overwrite an existing tag pointing elsewhere. It does not push by default.

```sh
git pull --ff-only
python tools/tag_history.py
# To publish only these historical tags, after reviewing them:
python tools/tag_history.py --push
```

The script never uses force-push and does not create tags for the pre-repository prototypes. For new versions, tag the actual reviewed release commit, not whichever commit happens to be HEAD.

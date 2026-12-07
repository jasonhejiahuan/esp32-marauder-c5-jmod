# Passive USB array · jmod 2.7.3

The Mac coordinates 1–4 selected C5 devices. Each physical device has one
endpoint owner and executes its complete receive-only channel plan locally.
USB serial number is matched to the firmware base MAC; port names are not identities.
Waveshare and XIAO retain separate firmware profiles and partition layouts.

## Supported native operations

`scanap`, `scancombined`, `scanall`, `sniffbeacon`, `sniffprobe`, `sniffdeauth` (receive only),
`sniffraw`, `sniffpmkid` (passive; `-c` only), `sniffsae`, `sniffpwn`, `sniffpinescan`, and `sniffmultissid`
use the same words as a single board. When array management is enabled,
the same commands in the cooperation console route to the coordinator;
`stopscan` stops the whole array. Without `--assign`, the Mac splits the current channel list automatically.
If that list contains both 2.4 GHz and 5 GHz, two boards each stay on one band instead of hopping between them.
`sniffpmkid -d` and `-l` stay on a single board. Other operational commands require disabling
array management and selecting an individual board. Observation selection indices
are never copied between devices. The network observation page can point a staged
batch at one connected ESP32. That selection is written only on the chosen board:
indices are not copied to other devices, and the channel plan is left unchanged.
The host includes the latest name, channel and RSSI from whichever board last saw
the object, so the target can receive it even if that board did not observe it itself.
The existing network tables aggregate AP/STA
identities, retaining source IDs; counts are observations, not distinct air packets.

## Configuration and hotplug

Connect members, then select the channel list and dwell time. Apply stores the
configuration; enable takes ownership without starting reception. Start defaults to continuous
reception in the array panel; the existing timed control retains its duration.
Default discovery dwell is 250 ms, raw capture 100 ms; accepted range is 50–5000 ms.
Standard channel numbers are validated, then firmware checks the configured country
and each driver channel selection. Invalid channels fail with an explicit error;
the application does not modify country settings or silently remove channels.

With both bands selected, two devices receive one band each. Additional devices
split the busiest band by channel count, retaining existing ownership when possible.
One remaining board receives the full requested list, grouped by band. A confirmed
USB/session loss triggers reassignment. Previously selected devices wait five
seconds after re-enumeration, verify identity/capability, then rejoin automatically.
New, unselected devices are shown without being automatically used.

Connection, reconfiguration and stop phases are visible in the UI. Device cards
show actual acknowledged mode, role, current channel, assigned channels and band
switch counter; requested channels are shown separately. Errors carry the operation
stage, reason and recovery hint. Unknown request outcomes release the link before
reconciliation; a 14-second retry delay permits the old 12-second firmware lease
to expire. Unsupported firmware is never sent speculative new operations.
Confirmed idle devices use the existing clean-close handshake when released,
so normal member removal does not unnecessarily wait for the lease to expire.
Stop cancels the desired task, including an in-flight start; reconnect does not
restart a stopped task. Server restart does not automatically resume a task.

## Wire/API additions

Capability: `passive-array-v1`. Existing Host_Connection v1 frames and operations
retain their byte layouts; the new operations are advertised in HELLO.

* `SURVEY_START=0x410`, COMMAND: `u32 generation,u8 mode,u16 dwell_ms,u8 count,count*u8 channels`.
  Wire modes are 1 Raw, 2 Beacon, 3 Probe, 4 Deauth observation, 10 AP/STA, 11 Combined, and 12 AP-only. These are not the native WiFiScan mode numbers (AP-only=6, AP/STA=49). Response is the existing capture
  start result (`u32 stream,u32 epoch,u16 snaplen,u8 clock`). Requires idle radio,
  storage, links, and a newer generation within the current host session.
* `SURVEY_STOP=0x411`, CONTROL: empty payload/result. Stops only the owned passive
  task; capture completion retains its existing ordered end event.
* `SURVEY_STATUS=0x412`, CONTROL: empty request. Result is
  `u8 version=1,u32 generation,u8 active,u8 mode,u8 actual_channel,u8 role,u16 dwell_ms,`
  `u16 native_mode,u32 channel_switches,u32 band_switches,u32 max_switch_us,i32 driver_error,`
  `u8 count,count*u8 channels,s work_mode`. Role: 0 standalone, 1 mixed, 2 2.4 GHz, 3 5 GHz.
  Channels/role are inactive after stop; the last plan generation and diagnostic
  counters remain available. Text `deviceinfo` also includes work_mode/work_role.
  Dashboard state includes work_mode/work_role even for standalone telemetry;
  disconnected state is explicitly unknown rather than a stale working role.

`GET /api/array` returns the cached membership and confirmed working state.
`POST /api/array` accepts enable/configure/start/stop/disable/retry, using existing
Origin/token checks. Start/configure fields: members, mode, channels, dwell_ms, distribution (`auto`/`manual`), manual_assignments (ID -> channel list), and
optional duration (0 continuous, at most 86400 seconds). Accepted means scheduled,
not applied: inspect phase and each device's confirmation. `/api/status` and SSE
carry the same array snapshot without additional serial readers or browser polling.
Completed captures are downloaded through `/api/array/capture/<device_id>/<capture_id>`.

## Assumptions and limits

* One C5 receives one channel at a time. A single board cannot provide simultaneous
  dual-band reception. A device assigned one band still hops among its channels.
* Channel assignment does not prove all wireless frames were received. Queue gaps,
  driver errors and capture sink errors are separate from over-the-air loss.
* Device clocks are independent. Each board keeps a separate PCAP; no precise
  cross-device time alignment is claimed. Existing per-device 256 MiB capture and
  four-entry retention limits apply; save needed captures before further runs.
* Mixed-band fallback reduces sampling density. The UI reports missing confirmation
  and source IDs; an unobserved channel does not establish that a target went offline.
* STOP is cooperative at executor boundaries. Control uses bounded queues and
  receive processing slices; USB transport recovery safeguards remain enabled.
* A PCAP write error or size limit requests a visible stop of the array. It does
  not silently discard further records while continuing to claim recording.
* First installation initializes a settings partition only after checking the
  expected board layout and every byte is erased (0xff). A nonempty partition
  which fails to mount is preserved. Existing configuration is not reformatted.

## Verification

Run the Python suite and frontend tests, plus the firmware passive-plan parser test.
The latter is included in the following command from the firmware repository,
using a Python with its test dependencies:

```sh
python3 -m unittest discover -s tests/host_connection -p 'test_*.py'
```
Membership tests cover two-to-one-to-two transitions, stable identity, error reporting,
and stopping while apply is pending. Hardware acceptance must record exact firmware,
board IDs, channels and duration, separating simulated loss, USB reset and physical
cable removal. Four-board operation needs two additional connected devices for
physical verification; neither unit tests nor a successful XIAO build proves it.

## Pages, commands and indicators (2.7.1)

Overview contains one status and performance card per physical identity. Coordination
controls live on a separate page. Both pages consume the shared cached snapshot;
secondary bridges use the primary visibility lease and refresh preferences, with
one pending telemetry request per board. Hidden/closed pages do not sustain device
performance polling. Work status remains available independently of that setting.

`array_commands.py` is the sole grammar for dashboard console and `marauder_cli.py`.
Explicit `--array auto` or `--array manual` can connect members from idle; plain
supported commands retain the configured policy when management is active.
`scanap` requires `passive-scanap-v1` and preserves native passive AP discovery.
Manual assignments cover exactly the requested channel set. Missing owners are
replaced temporarily, with confirmed roles shown only after firmware acknowledgement.
`array status` uses the cache. No command-line client opens a serial endpoint.

`SURVEY_MEMBERS=0x413`, CONTROL, takes two bytes: expected member count (0–4),
ready member count (0–expected). Empty result acknowledges the update. This operation
is advertised in HELLO; `passive-indicator-v1` advertises the RGB policy. It is sent
only when membership changes, including disable, not on each status sample. STOP
is prioritized before an indicator update. The policy is bound to the current host
session, cannot survive a new session unconfirmed, and respects EnableLED.

On Waveshare, expected count >=2 selects steady dim RGB values, scaled by the
existing strip brightness: idle (16,16,16), 2.4 GHz (0,32,4), 5 GHz (2,8,32), mixed
(16,0,24), missing member (32,12,0), driver error (32,0,0). Color and brightness
changes invalidate the render cache; unchanged frames are not sent again. No new
baud negotiation or timing-dependent blinking is involved. XIAO's single-color
hardware keeps its existing behavior; it cannot encode RGB role colors.

The original bright idle white LED meant the host session was still connected,
not that reception continued. The new multi-board idle indication stays dim white.

## Independent connections (2.7.2)

Connection intent is per physical identity, separate from selected membership and
capture intent. `POST /api/connections` accepts operation connect/disconnect and
optional device_id; without an ID it connects all present devices or disconnects
all known devices. Enabling cooperation does not start acquisition. Configuring
an inactive array only stores preferences. Disable stops owned captures and clears
member indicators while retaining independent connections.

Manual disconnect is persistent intent, including across USB removal/reinsertion.
Pending jobs finish before a clean stop/release; they cannot silently reconnect a
manually disconnected member. Unexpected session loss retains recovery behavior.

`POST /api/console` with device_id routes exclusively to that board's owner queue;
scope=array targets the coordinator. Per-board status queries are serialized with
commands, and independent tasks are excluded from eligible cooperative members.
Read-only queries to managed members retain their existing channel assignments.
`GET /api/device-console?device_id=ID&since=N` reads bounded cached logs, never USB.
Console tabs maintain independent cursors and drafts and request deltas only while
visible and the selected log revision changes. Clear/export operates on that tab.

Standalone Waveshare idle RGB is off. The 180 ms successful negotiation flash is
processed before idle rendering, so it is neither cancelled immediately nor left
on indefinitely. Multi-member dim indication retains precedence while managed.

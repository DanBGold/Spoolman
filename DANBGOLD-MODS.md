# DanBGold-mods

My modifications to [Spoolman](https://github.com/Donkie/Spoolman) **v0.27.1**, kept on the
`DanBGold-mods` branch. Everything else is unchanged from upstream. All features are in the new
web interface (`client_v2`); the server changes are backwards compatible, and new settings default
to off or to upstream behaviour.

## New features

### Reports tab – table report generator
A **Report Designer** modelled on the Label Designer, with saved designs (stored on the server).

- Reports of **spools**, **filaments** (with spool counts and gram totals) or **vendors**.
- Any built-in or extra field as a column, with its own header, alignment, width and a summary
  (sum, average, min, max, count).
- **Filters**, optional archived spools, up to three nested **group** levels with **subtotals**, a
  grand total, sorting, and an optional page break per group.
- **Header and footer**: title, subtitle, date, item count, footer text, "Page X of Y".
- Paper size, orientation, font size, margins and row shading.
- Live preview, **Print / Save as PDF**, **Excel (.xlsx)** and **CSV** export. Colour swatches
  print and show as filled cells in Excel; **hex colour codes are always exported as text** (so
  `000000` or `098647` never turn into numbers).
- Warns before discarding unsaved changes; picking the current report reloads it; **clicking a row
  in the preview opens that spool/filament/vendor in the Library** in a new tab.

### Spool locations built from extra fields
- Settings → General: **Use extra fields for location** and **Location Separator**.
- Spool extra fields get a **Location** checkbox. With the switch on, a spool's location is built
  from those fields in order (e.g. Room `A`, Rack `1`, Shelf `2` with `:` → `A:1:2`), is
  recomputed whenever the spool is created or edited, and is read-only in the UI.
- Turning the switch on offers to update every spool's location at once
  (`POST /api/v1/location/apply-extra-fields`).

### Filament transmission distance (TD)
- New filament field **TD** (HueForge transmission distance), **0.0 = solid** to **100.0 =
  transparent**, shown in the colour editor **between the hex code and the opacity**, with a
  slider like the opacity one. Available in the API (`td`) and as a report column.
  Adds database migration `7d3e2a91c4b5` (one nullable column).

### Label Designer
- **Metric / Imperial units switch**: every length (label size, element positions and sizes, fonts,
  paper, margins, spacing) can be shown and entered in mm or inches. Designs are still stored in mm.
- Spool search for printing now returns **every match** (it stopped at 20); the `/search`
  endpoint's maximum `limit` is raised from 100 to 1000.
- Title capitalised to "Label Designer".
- Warns before discarding unsaved changes, except when only **Skip Items** changed.
- **"Did the labels print OK?"** after printing (browser, server printer or P-touch). Yes clears the
  labels waiting to be printed (the ticked spools, which also leave the "needs a new label" list, or
  the filaments or location) and, on a sheet, sets Skip Items to (skip + labels printed) modulo
  labels per page, so the next print carries on where this one stopped. No closes the dialog and
  changes nothing. File export doesn't ask.
- **QR codes without the server's address**: the URL encoding now holds only `/spool/show/<id>` (or
  `/filament/show/<id>`). Spoolman's scanner adds the base URL from Settings; older labels with a full
  link still scan. If the server's address changes, only the Base URL setting needs changing. A
  phone's own camera app can't open these; the Custom URL encoding with a full address still can.

### Location labels and scanning a spool into a location
- The Labels page has three tabs, **Spool**, **Filament** and **Location** (`/labels`,
  `/labels/filament`, `/labels/location`), each with its own designs. A new design belongs to the tab
  it was made on. The old `/utilities/location-labels` address forwards to the Location tab.
- The **Location** tab designs labels for storage locations. Fields: `{location}` and, when locations are built from extra fields, one per location
  field (e.g. `{location.room}`, `{location.rack}`). The Print tab has a form with one box per
  location field (a dropdown for choice fields); it warns about a field skipped before a filled
  one, or a value that doesn't fit its field, since such a label wouldn't scan back correctly.
- Its QR code holds only the location text (e.g. `A:2:1`), whatever the QR encoding: it's for
  assigning spools, not a link.
- A spool's **Scan location** button scans a location label and moves the spool there. With
  locations built from extra fields, the location is split on the separator and fills in the
  location fields in order (a part that doesn't fit its field is refused).
- It then asks whether to print a new label. Yes marks the spool **To print**: stored on the server
  (`label_print_queue` setting), so it works across devices. The Print tab ticks marked spools,
  shows a "To print" badge and a **To print (n)** quick-select, and drops a spool from the list
  once its label is printed or saved, or when it is unticked.

### Bulk Location (Utilities)
Utilities > Bulk Location moves several spools to one location. Scan or enter the location, then the
spools; the camera stays on between scans. A handheld scanner works too: either box takes a location
or a spool code. Save (after a confirmation) moves every listed spool and clears the list; Cancel
(also confirmed) clears the form. Another location while spools are listed asks to save them first and
then continues there, or to change only the location. Spools that couldn't be moved stay listed. A
printer slot takes one spool. Code: `routes/utilities/bulk-location`, `utils/bulkScan.ts`.

### Print on the server's printer from any device
- Labels and reports get a **Print on <printer>** button: the browser sends the same page it
  would print, the server renders it to PDF with a [Gotenberg](https://gotenberg.dev)
  (headless Chromium) service and prints it through the host's CUPS. Works from phones too.
- Settings → General → **Printer** picks the CUPS queue (default: the host's default printer).
- Settings → General → **Printer types** marks each printer as a **label** or **report** printer
  (or both). The print picker shows the type, and Spoolman asks before printing labels on a report
  printer or a report on a label printer. Stored in the `print_printer_roles` setting.
- **Label size on Zebra printers**: the design's paper size goes with each job, so a different roll
  only needs the matching design (it used to print at the size the queue was set up with). In the
  designer, a custom paper that matched the label follows when the label is resized.
- API: `GET /api/v1/print` (status and printers), `POST /api/v1/print` (`html`, `title`, `copies`).
- Enable with `SPOOLMAN_PDF_RENDERER_URL=http://gotenberg:3000`, a `gotenberg/gotenberg:8`
  service, and the host's `/run/cups` mounted into the Spoolman container (see below).

### Brother P-touch tape printer (PT-D610BT)
- A print queue named like a P-touch (e.g. `Brother_PT-D610BT`, a raw CUPS queue for the printer
  shared from a Windows PC) is printed in the printer's own raster commands, built on the server
  (`spoolman/ptouch.py`), since Brother has no Linux driver for it on ARM and a Windows share
  passes data straight through. The commands copy what Brother's Windows driver sends (captured
  with "print to file"; a test checks against that capture), with the option bits from Brother's
  raster reference for the 128-pin 180 dpi PT models.
- The Pi signs in to the Windows share with a local Windows account made for printing
  (`smb://<user>:<password>@<PC>/Brother%20PT-D610BT`); a Microsoft/Entra work account is refused.
- Print to it opens a dialog like the P-touch Editor's: Copies, Quality (Standard / High
  Resolution), Auto Cut, Chain Print, Special Tape (No Cut) and Mirror Print, with Print and Cancel.
  It starts from the choices made last time (`ptouch_print_options` setting, shared by all devices).
- The tape is the width closest to the label's height (3.5-24 mm); the label prints at true size,
  centred across the tape, and anything outside the tape's printable area is left off.
- Reports and other page printing refuse a P-touch queue (it would print the PDF as garbage).

### Field names say what they belong to
- Fields that vendors, filaments and spools share are labelled with their owner, e.g. **Vendor Name**,
  **Filament Name**, **Spool ID**, **Filament Comment**, everywhere in the app and as default report
  column headers. English only; the API and database are unchanged.

### Choice fields: rename and remove choices
- In Settings → Extra Fields, every choice of a choice-type field has a pencil (or double-click it) to
  rename it and an × to remove it, saved ones included (upstream only lets you add choices).
- Saving carries the change over: a renamed choice is renamed on every spool, filament or vendor
  that has it, and a removed one is taken off them, after a confirmation naming the choices removed.
  The default value follows too. The API takes `renamed_choices` (old name → new name) on
  `POST /field/{entity}/{key}`; existing choices left out of `choices` are removed.

### Character extra fields
- A new extra field type, **Character**, holds exactly one character (e.g. a shelf or slot that is
  a digit or a letter). It edits as a one-character box, filters by exact value, can be grouped
  on in the dashboard, and works as a location part (a scanned location QR code fills it too).
- An existing **Integer** field can be changed to Character in Settings → Extra Fields when every
  stored value is a single digit (0-9): each value and the default become the same digit as a
  character, after a confirmation. Otherwise the change is refused, naming the values that don't
  fit. There is no way back to Integer. On the Pi, Rack, Shelf and Container were converted.

### 3D printers (Utilities)
Utilities > 3D printers lists the 3D printers with a name, brand and model, and adds, edits and
deletes them. Each printer stands at a location made of the first two location extra fields:
Room/Printer holds the printer type and Rack/Unit its number among printers of that type. The
number is filled in as the lowest free one, so the only printer of a type is 1, and two printers
can't share a type and number. Choosing "New type..." adds a type to the Room/Printer choices. The
list is kept in the `printers_3d` setting (id, name, brand, model, room, rack), ready for sending
filament details to a printer when a spool moves to its location.

**Creality printers with a CFS or filament rack** (K2 Plus, K3, SparkX i7/i8; a rack counts as
CFS 1): give the printer its IP address and the connection "Creality (K2, K3, SparkX)". The third and fourth location fields then name a slot:
Shelf/CFS is the CFS box (1-4, or 0 for the spool holder) and Container/Slot the slot (1-4 or A-D).
- Moving a spool into a slot (or changing its filament) writes the slot's material type, brand,
  name, colour and nozzle range (extruder temperature -30/+20, or by material) over the printer's
  port 9999 WebSocket (`modifyMaterial`, as Creality Print does). RFID-tagged slots are left to
  the tag. Writes wait while the printer prints. "Send now" on the page writes every slot again.
- The spool is matched to the printer's own material list (`reqMaterials`, cached for a day): same
  brand and product ("Hyper PLA Black" is Hyper PLA, 01001), else "Generic <type>". The match's code,
  type, name and temperatures are sent. "PLA+" is PLA to a printer. The SparkX i8 doesn't report
  which slot feeds, so its filament use isn't counted.
- When a spool leaves a CFS slot nothing is sent: the CFS senses that the slot is empty. When one
  leaves the spool holder (moved, archived or deleted) and no other spool is there, the holder is
  written blank. The printer has no command for this, so the blank values are read back to check.
- Every 5 s Spoolman reads Moonraker (port 7125) `box` and `print_stats`: the slot feeding the
  nozzle and the print's filament used; the difference is taken off the spool at that slot. Don't
  also turn on Moonraker's own [spoolman] section, or use is counted twice.
- The page shows each printer's state and a Recent activity list (GET /api/v1/printer3d/status,
  POST /api/v1/printer3d/{id}/sync). Code: `spoolman/printers3d.py`.

**Snapmaker U1**: connection "Snapmaker U1". Container/Slot is the toolhead (1-4 or A-D);
Shelf/CFS isn't used. The filament is set with the firmware's `SET_PRINT_FILAMENT_CONFIG` through
Moonraker (port 7125) and read back. Toolheads read from an official RFID tag are left alone. The U1
forgets a toolhead's filament when it is unloaded, so load first, then move the spool in Spoolman.
Filament use isn't counted.

**One spool per printer slot.** Putting a spool in a slot that already has one (editing its location
fields, scanning a location label, adding a spool, dragging on the dashboard, or unarchiving) asks
first: cancel, clear the old spool's location, or clear it and archive that spool. It applies to
every listed printer, connected or not, when the location names a slot (the fourth field, or 0 in
the third for the spool holder). The spool panel asks when Save is pressed, so passing through
another slot while editing doesn't count
(POST /api/v1/printer3d/occupants, `slotGuard.svelte.ts`).

### Cancel, Save and Duplicate
The spool, filament and manufacturer panels no longer save each edit as it is made. A bar at the
bottom has **Cancel** (back to what is stored), **Save** (everything edited, as one change) and
**Duplicate**. Showing something else, closing the panel or leaving the page with unsaved changes asks
first. Edits are kept apart from the inventory cache (`library/panelEdits.svelte.ts`, `EditBar`,
`EditFields`), so lists show the stored values until Save. Duplicating:
- a **spool** opens the Add spools form filled in like it, as a full, unused one; its location is left
  out when that is a printer slot. Once added, the panel shows the new spool.
- a **filament** opens the Add spools form on a new filament like it (as before, from an icon).
  Once added, the panel shows the new filament.
- a **manufacturer** asks for the new name, then adds it with the same details, without filaments.

### NONE in multi-choice fields
In a multi-choice extra field (RFID), ticking a choice named **NONE** clears the others, and ticking
any other choice clears NONE (`utils/choices.ts`).

### New spools start like the last viewed one
The Add spools form starts with the location, RFID (`rfid`) and spool type (`spool_type`) of the
spool whose panel was open last on that device (`library/lastViewed.ts`), with a note saying which.
The location is left out when it is a printer slot. Duplicating still copies the chosen spool.

### Fill level on new spools
Adding a spool offers only **Full** or **Remaining Weight** as the fill level (upstream also has
used and measured weight).

### Editable remaining weight
The spool panel has a **Remaining Weight** box below Spool Net Weight: weigh what is left and type
it in, and the used weight and gauge follow (used = full weight - remaining). It saves like the
other fields, as `remaining_weight` on PATCH /spool/{id}. Remaining rather than used, because what
is left can be measured while the amount on a new spool is never exact.

### Spool type in the filament's spool list
Each spool row in the filament panel shows the spool's **Spool Type** extra field (key `spool_type`,
e.g. Fixed, Refill, Refill w/spool) as a small tag after its usage. Spools without one show no tag.

### Dashboard: stored spools, spools on printers, or all
- The dashboard has an **All / Stored / On printers** choice. A spool is on a printer when its
  Room/Printer is the type of a printer under Utilities > 3D printers; every other spool is
  stored, unassigned ones included. The choice is in the URL (`show=`) and remembered per browser.
- Cards with none of the spools shown are left out, but grouped by Room/Printer every printer (or
  storage room) keeps its card. Renaming, adding and deleting groups needs **All**.
- Grouped by Room/Printer, each spool on a printer shows its **CFS and Slot** ("Spool holder" for
  CFS 0), and its unit number when there are several printers of that type.

## Fixes
- **Updates show up immediately**: HTML pages are now sent with `Cache-Control: no-cache`, so
  browsers stop showing the previous version after an update.
- **iPhone Home Screen app**: the top bar (including the scan button) no longer sits under the
  status bar; the footer, mobile detail sheet and messages stay clear of the home indicator.

## Running it
Build the client (`client_v2`: `npm ci && npm run build`; legacy `client`: `npm ci && npm run
build`), then `docker build -t spoolman-danbgold .` and use that image in place of
`ghcr.io/donkie/spoolman` in `docker-compose.yml`. For the phone camera (QR scan button) Spoolman
must be served over HTTPS, e.g. behind a Caddy reverse proxy with `tls internal`.

For server-side printing, add the printer to the host's CUPS (e.g. `lpadmin -p MyPrinter -E -v
ipp://printer.local/ipp/print -m everywhere`), then in `docker-compose.yml` add to the Spoolman
service `volumes: - /run/cups:/run/cups` and `environment: - SPOOLMAN_PDF_RENDERER_URL=http://gotenberg:3000`,
plus a service `gotenberg: { image: gotenberg/gotenberg:8, restart: unless-stopped }`.

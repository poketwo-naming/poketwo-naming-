# Pokétwo Naming Bot 🎀

A Discord bot designed to help Pokétwo players manage and name their Pokémon collection!

## Features

- **Recognize Spawns** - Identify every Pokétwo spawn from its image and display confidence
- **Type Icons** - Prefix each prediction with its primary and secondary type emojis
- **Type Pings** - Choose Pokémon types to get pinged for, including dual-type spawns
- **Best Names** - Show the shortest localized name, romanized for nicknames
- **Catch Starboards** - Post rare/regional and partner Eevee/Pikachu, shiny, and Gigantamax or extreme-IV catches
- **Player Profiles** - Show catch, IV, shiny, Gigantamax, MissingNo, and shiny box statistics
- **Bot Status** - Check if the bot is online

Spawn recognition prefers the original image URL, starting Discord's resized
media proxy after 0.2 seconds if the original stalls, or immediately if it
fails. Prediction previews are included in the initial response rather than
added with a follow-up message edit. Predictions
are cached only for identical image contents, not by image URL.
Reported Venipede and Scyther images are also used as close-match references
for their resized spawn images.

When Vivillon joins a server, it posts a naming introduction and the optional
support embed in the system channel or another accessible text channel. The
introduction points to `v!help` for command explanations. To
enable naming, join [Butterfly Garden](https://discord.gg/butterflygarden)
(server ID `1530949341013868635`) and open a ticket. You can also open a ticket
there for issues or questions. The bot needs permission to view the channel,
send messages, and embed links to post the introduction.

## Commands

Every `v!` command also works with a capital `V!` prefix.
The `/tp` and `/qp` slash commands share selections with their `v!`
counterparts. Their `add` and `remove` options accept space-separated names;
you can use both together as long as a name isn't in both options. With no
options, the slash commands open a private settings menu.
`v!profile [@member]` immediately shows a profile image with the member's avatar,
catch statistics, and Box Shiny count; it needs Attach Files permission.
New recognized catches update profiles automatically. Restricted staff
can run `v!backfill` to import past catches and Pokémon mystery-box rewards from
readable text channels and active threads. The progress message shows the
current channel, channels processed, messages scanned, and catch messages found.
Previously scanned channels are skipped, and inaccessible channels can be retried
after granting View Channel and Read Message History permissions. Deleted messages
and inaccessible or archived threads cannot be imported. Unboxing IVs are
recorded only when the reward message includes an IV percentage; the profile
card displays only the Box Shiny count for unboxings.
Use `v!backfill #channel` to start at that text channel or active thread and
continue through subsequent channels in the scan order. Previously completed
channels are skipped. If the bot restarted mid-channel, that channel is scanned
from the beginning; already imported catches are not counted twice.
After the MissingNo backfill fix, completed-channel markers are reset once;
run `v!backfill` again to recover previously missed MissingNo catches.

`v!rafk` shows your current server's reserves. **FFA** releases your chosen
reserves immediately: enter listed Pokémon names separated by commas, or enter
a server category name. **All FFA** releases all of your reserves in that
server. Long lists have Previous and Next buttons. **Announcement** requests
staff approval; denying it does not restore your reserves. Pokémon still
reserved by someone else are excluded from the announcement. Category
announcements also list category Pokémon you did not release as exceptions.
Staff approval rechecks the reservations before announcing. Long announcements
are sent as an attached text file.
Requests from every server currently go to channel `1572693324815667270` and
ping role `1574935908153557103` for approval. They are reviewed by members
with restricted-command permission in that channel's
server (`v!permission`, administrators, or the server owner). Approved
announcements go to channel `1531481080618680556` and ping role
`1532824522120495296` without showing the source server. Released-reserve controls and pending
reviews survive bot restarts.
If announcement delivery cannot be confirmed, staff must check the channel
before posting manually rather than retrying the same request.

Use `v!settings` → **Starboard** to select separate channels for the main
(listed rare and regional Pokémon, Partner Eevee, and Partner Pikachu), shiny, and Vivillon (Gigantamax, IV below
10%, or IV above 90%) boards. Clear a channel selection to disable that board.
Changing these channels requires Manage Server. Catches can appear on multiple
boards, and Gigantamax and extreme-IV matches each receive their own post.
Posts link to the original catch. Pokétwo's gender emoji, labeled IVs and shiny
streak counts are recognized; chain values are shown when present in the catch
message. Custom sprites such as Peakychu are used on catch posts, including
shiny posts when a separate shiny sprite is unavailable.
Use `v!settings` → **Naming** → **Sprite Theme** to switch between Normal and
Christmas artwork for spawn predictions and non-shiny starboard posts. The
setting is per server and defaults to Normal. Christmas artwork is used only
when a matching `Christmas_Sprites/<Pokémon name>.png` exists; other Pokémon
keep their usual artwork. The shiny starboard always keeps its usual artwork.
Use `v!settings` → **Naming** → **Naming Mode** to choose Assisted (embeds and
copy-ready catch commands) or Not Assisted (plain-text predictions without
embeds or copy-paste content).
Turning Naming off stops spawn recognition and image downloads in that server;
other servers and features remain active.
Use `v!settings` → **Roles & Channels**, then the next page, to select channels
where Vivillon should not identify spawns. This only disables naming predictions;
starboards and other bot features continue to run in those channels.
The Special Reserve Channel setting is also on this page.

`v!startspecial [#channel]` or `v!start special [#channel]` starts a fresh
special reserve board in the selected or current channel. Starting a new board
clears the previous board's claims and special reserves. Members can claim
multiple slots, waiting 15 seconds between claims. `v!add Pikachu, Eevee` fills
claimed slots in order (five choices each); `v!remove Pikachu` removes a Pokémon
from the member's slots. `all Meowth` adds every recognized form but counts as
one choice; remove the group with `v!remove all Meowth`. These commands only
change the special list, not regular reserves. The board displays all slots,
showing `@user` and `no pokemon` for unclaimed slots. Claimed slots show the
member and their Pokémon. `v!list` shows the special organization, while
`v!r list` shows your regular reserves (or another member's with `v!r list @user`).
Red butterflies mark unclaimed slots and green
butterflies mark claimed slots. `v!end` removes the buttons but keeps the
finished board visible. Existing regular reserves are not changed when the
board is ended or reset.
Vivillon starboard posts show the Gigantamax spawn rate when a rate is known,
including on overlapping low- and high-IV posts. Other missing spawn rates
are labelled unknown. The shiny board
increments the trailing number in its channel name after every shiny post,
respecting a higher manually set number. The bot needs View Channel, Send
Messages, Embed Links and, for the counter, Manage Channels. Discord rate limits
channel renames; errors are logged.

| Command | Usage | Description |
|---------|-------|-------------|
| `v!ping` | `v!ping` | Check bot status and latency |
| `v!profile` | `v!profile` or `v!profile @member` | Show saved catch and shiny box statistics |
| `v!backfill` | `v!backfill` or `v!backfill #channel` | Import past profile history from the beginning or a selected channel (restricted) |
| `v!tp` / `v!typeping` | `v!tp`, `v!tp water fire`, or `v!tp remove water fire` | Open the type-ping menu, enable types, or remove types |
| `v!qp` / `v!questping` | `v!qp`, `v!qp kanto johto`, or `v!qp remove kanto johto` | Open the quest-ping menu, enable regions, or remove regions |
| `/tp` | `/tp add:water fire` or `/tp remove:water fire` | Add or remove type pings using the slash command's options |
| `/qp` | `/qp add:kanto johto` or `/qp remove:kanto johto` | Add or remove quest-ping regions using the slash command's options |
| `v!support` | `v!support` | Show the optional GoFundMe support link |
| `v!tz <day\|night\|dawn\|dusk>` | `v!tz night` | Find one place in that local-time phase and get a Pokétwo timezone command |
| `v!sr <pokemon>` | `v!sr Pikachu` | Show a Pokémon's spawn rate and artwork |
| `v!report` | Reply to a Pokétwo catch announcement with `v!report` | Submit a stolen-reserve report when reserve evidence is available |
| `v!api` | `v!api` | Display API and spawn-recognition performance |
| `v!apislow` | `v!apislow` | Break down the slowest recent spawn response |
| `v!servers` | `v!servers` | List every connected Discord server and ID |
| `v!premium` | `v!premium` | Show the current server's premium tier |
| `v!premium add <tier> <server_id>` | `v!premium add gold 123456789` | Owner-only tier grant from the main server |
| `v!resume` | `v!resume` | Resume Pokétwo in the current channel (restricted) |
| `v!r all` | `v!r all` | Resume Pokétwo in every tracked paused channel in this server (restricted) |
| `v!pause` / `v!p` | `v!p` | Pause Pokétwo in the current channel (restricted) |
| `v!pause all` / `v!p all` | `v!p all` | Pause channels with a confirmed incense purchase in the past 10 hours (restricted) |
| `v!poff` | `v!poff` | Disable automatic pausing after confirmed incense purchases in this server (restricted) |
| `v!pon` | `v!pon` | Re-enable automatic pausing after confirmed incense purchases in this server (restricted) |
| `v!r add <pokemon,...> <@user>` | `v!r add Pikachu, Eevee @user` | Reserve multiple Pokémon for a member (restricted) |
| `v!r add all <pokemon,...> <@user>` | `v!r add all Arceus, Eevee @user` | Reserve all matching forms (restricted) |
| `v!r remove <pokemon,...|category> [@user]` | `v!r remove rare @user` | Remove Pokémon or all reserved members of a category (restricted) |
| `v!r e <@user>` | Reply to a reserve list with `v!r e @user` | Confirm an exchange of the user's reserves to members in the list (restricted) |
| `v!r search <pokemon\|category>` | `v!r search Pikachu` or `v!r search rare` | Show reservations; category results end with unreserved Pokémon |
| `v!r list [@user]` | `v!r list @user` | List your regular reserves or one member's reserves |
| `v!reserve list [@user]` | `v!reserve list @user` | Long-form reserve list command |
| `v!rafk` | `v!rafk` | Release your reserves or a category and request a staff-approved FFA announcement |
| `v!r clear` | `v!r clear` | Confirm and clear all server reserves (restricted) |
| `v!grab` | Reply with `v!grab` | Preview a reserve list, add its unique users to ready-up, or manage reserves |
| `v!readyup` | `v!readyup` | Show a ready check for users added from `v!grab` (restricted) |
| `v!readyup clear` | `v!readyup clear` | Clear the server's ready-up queue and end its active check (restricted) |
| `h!grab` | Reply with `h!grab` | Same category support, delegated through h!r, then v!r |
| `v!sh [pokemon]` | `v!sh Pikachu` | Start/switch a hunt, or show your current hunt |
| `v!sh all <pokemon>` | `v!sh all Meowth` | Hunt every form of that Pokémon |
| `v!sh clear` | `v!sh clear` | Clear your shiny hunt |
| `v!gsh` | `v!gsh` | Copy this server's shiny hunt to every server and keep it synced |
| `v!gcl` | `v!gcl` | Copy this server's collection to every server and keep it synced |
| `v!gsync` | `v!gsync` | Turn global shiny hunt and collection sync on or off separately or together |
| `v!cl add [all] <pokemon,...|category>` | `v!cl add Pikachu, Eevee` or `v!cl add rare` | Add Pokémon, a family, or every Pokémon in a server category to your collection |
| `v!cl remove <pokemon,...|category>` | `v!cl remove Pikachu, Eevee` or `v!cl remove rare` | Remove Pokémon or every Pokémon in a server category from your collection |
| `v!cl search <pokemon>` | `v!cl search Pikachu` | Check whether a Pokémon is in your own collection |
| `v!cl list` | `v!cl list` | List your own collection |
| `v!cl clear` | `v!cl clear` | Clear your own collection |
| `v!dex append` | Reply to your Pokétwo Pokédex with `v!dex append` | Track Pokémon below your catch goal on this and subsequent visited pages |
| `v!dexhelp` | `v!dexhelp` | Choose a catch goal, pause pings, select 1, 2, 5, 10, or all targets, or clear the dex queue |
| `v!permission <role_id>` | `v!permission 123456789` | Grant a role restricted-command access |
| `v!training` | `v!training` | Show reviewed training images in the review channel |
| `v!export_training` | `v!export_training` | Download reviewed images for retraining |
| `v!help [page]` | `v!help 1` | Paginated command explanations |
| `v!commands [page]` | `v!commands 1` | Categorized command list |
| `v!moveset <pokemon>` or `v!ms <pokemon>` | `v!moveset Pikachu` | Show all moves a Pokémon can learn, organized by level and method |
| `v!box` | `v!box` | Show all boxes and how full they are (limit 7,500 each) |
| `v!box create <name>` | `v!box create Daycare` | Make a new box |
| `v!box append [box] [--c]` | Reply to a Pokétwo list with `v!box append Daycare` | Append the current page and follow page arrows; `--c` clears the box first |
| `v!box list [box]` | `v!box list Daycare` | Browse boxes or the Pokémon in one box |
| `v!box remove <box> <number\|Pokémon> [all]` | `v!box remove Daycare Pikachu all` | Delete stored Pokémon |
| `v!box transfer <from> <to> <number\|Pokémon> [all]` | `v!box transfer Daycare Eggs Pikachu` | Move Pokémon between boxes |
| `v!box copy <source> <new name>` | `v!box copy Daycare Backup` | Duplicate a box; add a destination to copy entries into an existing box |
| `v!box tag / untag / tags / tagged` | `v!box tag Daycare 1 egg-move` | Track and browse egg-move tags |
| `v!box rename / delete / clear / reset` | `v!box rename Daycare Eggs` | Rename, delete, or wipe boxes |
| `v!dc [box]` | `v!dc Daycare` | Show the selected number of compatible pairs from `v!dc menu`, with ready-to-paste commands for phone and PC |
| `/dc [box] [count]` | `/dc box:Daycare count:2` | Use your account's boxes in any server or DM, including as a user-installed app, and choose the number of pairs (defaults to one) |
| `v!dc menu` | `v!dc menu` | Change pair selection, output, and the number of pairs returned by `v!dc` |
| `v!boxhelp` | `v!boxhelp` | Show the full list of box commands |

Type and region names are case-insensitive. Adding names preserves existing
selections; use the menu to turn individual options off. If any name is
unrecognized, no selections are changed.

Quest pings match a Pokémon's species origin region. Regional forms also match
their form's region, and Kitakami and Paradox are additional categories, so
some Pokémon match more than one selection. Kitakami covers Pokémon introduced
in Kitakami and Bloodmoon Ursaluna, not the entire Kitakami Pokédex.
Chef Dente, Smearguru, Peakychu, Mosslax, Prof Tangrowth, and DJ Rotom match
only Pokopia, not their underlying species' origin regions.

Use quotes around multiword box names when a command has more than one box
argument, for example `v!box transfer "Main Box" "Egg Box" 1`.
`v!box append` reads the current page of a replied Pokétwo list and follows its
page-arrow edits for 30 minutes after the latest page change, or until the bot
restarts. Each Pokémon number is added only once per box; the status shows
the number newly added and the total currently stored. Pages not visited while
tracking are not imported. Pokémon stored before numbers were saved cannot be
deduplicated or used by `v!dc`; clear and re-import that box to replace them.
`v!dc` finds the selected number of pairs of distinct numbered Pokémon using
egg groups and gender; mixed-gender species need their gender visible in the
list that was appended.
The plain-text result shows the selected box name and pair count, with an
inline daycare command for phone copying and a fenced command block for PC
copying. **Next Pairs** shows the next compatible pairs without removing anything
from the box; it cannot detect Pokémon already in Pokétwo's daycare. Large pair
lists are split across multiple messages.
The `/dc` box option suggests your boxes as you type; `count` must be at least
1 and returns up to the number of compatible pairs available.
On startup, global application commands are synced automatically. If Discord
rejects the bulk sync because the app has an Activity Entry Point, the bot
updates its registered commands individually and leaves other existing remote
commands in place.
Boxes and daycare preferences are saved per Discord account, so `/dc` can use
them in every server. Existing per-server data is merged on upgrade; boxes with
the same name but different contents remain available under server-labelled
names.

On startup, the bot posts the current `UPDATE_ANNOUNCEMENT` from
`announcements.py` to channel `1574489953444827146` once per announcement text.
Each update post pings the configured announcement role
`1574502724370825286`. Replace the summary with only the latest changes alongside
each bot update; do not append previous updates. Restarts with unchanged
announcement text do not post duplicates. The bot automatically
publishes each update to announcement-channel followers. The channel must be an
announcement channel and the bot needs permission to send messages there. If
publishing fails, the bot logs the error and retries the same message on the
next startup or reconnect.

In grabbed lists, `Booster` is treated as a heading rather than Flareon's
localized name when a Pokémon follows the member mention.

In channel `1531476097970212915`, spawn guesses below 50% confidence include
**Yes/No** review buttons. Yes saves the image under the predicted Pokémon
folder. No opens a modal for the correct Pokémon name, creating that folder
when necessary. Higher-confidence guesses use normal naming output. Reviewed
images can be downloaded with `v!export_training` before retraining. The
threshold can be changed with `REVIEW_CONFIDENCE_THRESHOLD`.

Multiple members can reserve the same Pokémon; each receives the reserve ping
when that Pokémon is recognized. Existing single-member reserves remain valid.
`v!r search <pokemon|category>` and `v!r list` are available to everyone.
Category searches show each Pokémon's reserving members first, followed by
the Pokémon with no reservations. Use the page buttons for longer results.
Category names take precedence if they match a Pokémon name.
`v!r add` and `v!r remove` are restricted to administrators and members with the
configured restricted role. Removing a category removes those Pokémon reserves
for all reserving members, or only the mentioned member when `@user` is supplied.
For collections and reserves, `Nidoran male` selects Nidoran♂ and
`Nidoran female` selects Nidoran♀. Use `v!cl add all Nidoran` or
`v!r add all Nidoran @user` to add both.

To report a stolen reserve, reply to Pokétwo's catch announcement with
`v!report`. The reporter must have a current Vivillon reserve for that Pokémon
or be mentioned in another naming bot's reserve ping on the corresponding
spawn. A report is rejected if the catcher also has a known reserve. If no
spawn is linked to the catch, Vivillon checks its own current reserves against
the name in the catch; other naming-bot reserves cannot be verified.
For Vivillon to use another naming bot's message as evidence, that message
must reply to the linked Pokétwo spawn before the catch, start with the Pokémon
name, and include user mentions on a `Reserve pings:` or `Reserved:` line
(in its content or embed). If a catch names only a species with custom forms,
one matching naming-bot prediction identifies the form; conflicting predictions
prevent the report. With no prediction, only a reserve of the name in the catch
is used and the report notes that the form is unverified. Predictions are
recognition guesses, not guarantees. Submitted reports mention the catcher and
reporter in channel `1532512015703085147`, with the catch link and trade thread
`1538294047095922748`. If a report fails unexpectedly, Vivillon replies with an
error and logs the exception for troubleshooting.

Reserve categories `gmax`, `eevos`, and `paradox` cost 35,000 PC; `rare`,
`regional`, and `events` cost 45,000 PC. The higher price applies when
categories overlap, and these category prices take precedence over spawn-rate
prices. Gigantamax catches cost 35,000 PC. Enchanted/Rotten Applin,
Oracle/Witch Meowscarada, Medusa/Statue Simipour, and Elixir/Cauldron Reuniclus
cost 45,000 PC. Other Pokémon use their nearest spawn-rate tier, interpolated
between listed prices and rounded to the nearest 2,500 PC, with a 2,500-PC
minimum and 50,000-PC maximum. Rates use the denominator in the
[Pokétwo chance CSV](https://gist.githubusercontent.com/WitherredAway/1bc525b05f4cd52555a2a18c331e0cf9/raw/a9c321427ad935b1de74660c0116731a001140ac/pokemon_chances.csv);
live rates may differ. Custom forms use their own listed rate when present, or
their species' rate otherwise. Reports are not sent when a rate is unavailable.

Normal naming output uses a transparent official Pokémon artwork thumbnail
from PokéAPI, selected for the predicted Pokémon form. The spawn image is still
used for recognition and low-confidence review. The catch command uses the
configured best name for each recognized Pokémon. A matching image in
`pokemon_sprites/<Pokémon name>.png` overrides the official artwork for custom
Pokétwo variants. When no custom sprite is available, custom variants use the
recognized spawn image instead of misleading base-species artwork.

For `v!grab` and `h!grab`, a category name before a user mention (for example,
`rare - @user - Pikachu`) appears as one `rare - @user` preview entry; confirming
adds every Pokémon in that category to the user. A space before a separating
hyphen is enough (for example, `@user ditto -pikachu`); unrecognized names are
skipped without discarding other valid names. The All forms toggle only
expands an entry when its original text requests all forms. Grab and reserve
exchange include regional forms for `all <Pokémon name>` (for example,
`all Articuno` includes Galarian Articuno). Exchange skips forms the original
user does not have reserved.

Click **Readyup** on a `v!grab` preview to add each mentioned user once to that
server's ready-up queue. Run `v!readyup` to show the Ready button and the
not-ready/ready user lists and ping everyone in the queue; only queued users can
mark themselves ready. When everyone is ready, the command runner is mentioned
in a follow-up message.
`v!readyup` and `v!readyup clear` are restricted to administrators and
configured restricted roles. Use `v!readyup clear` to clear the queue and end
the active check.

When Pokétwo confirms an incense purchase with `Incense has been bought` or
`You purchased an Incense for 50 shards!`, this bot pauses Pokétwo in that
channel and confirms the pause, or reports if it could not pause. This blocks
Pokétwo from sending messages; it does not send an incense pause command. Use
`v!poff` to disable this behavior in the server, or `v!pon` to re-enable it.
`v!p` manually pauses the current channel; `v!resume` resumes it, and restricted
staff can use `v!r all` to resume every tracked paused channel in the server.
`v!p all` (or `v!pause all`) pauses channels in the current server with a
confirmed incense purchase at most 10 hours ago, skipping older purchases.
Purchases are tracked even when automatic pausing is disabled and survive bot
restarts, but purchases before this update or while the bot was offline are not
tracked.

MissingNo detection immediately denies Pokétwo's Send Messages permission in
the current channel, asks staff not to catch it, and pings role
`<@&1573065640762151003>`. Administrators configure a restricted staff role
with `v!permission <role_id>`; that role can use the restricted pause/resume
commands to restore Pokétwo's previous permissions. The bot requires
**Manage Channels** permission for this pause/resume feature. A MissingNo
reserve still receives a ping in the naming output.

Spawn recognition and MissingNo handling require Bronze, Silver, or Gold
premium access. Other informational and configuration commands remain usable.

Multiple members can shiny hunt the same Pokémon. `shinyhunt:` pings them in
the naming message. An active reservation replaces the shiny-hunt and collection
lines with the reserved member. Use `v!sh all <pokemon>` to hunt all forms,
including regional and custom forms, of the same species. A hunt for a single
form still only matches that form. Chain tracking is not stored.

Collections are personal and unrestricted: each member can only modify their
own collection. Use `v!cl add <category>` to add every Pokémon from a
server category to your collection. Spawn output lists shiny hunts before
collections. A reserve replaces both sections.

Shiny hunts and collections are server-specific by default. `v!gsh` and
`v!gcl` each replace the corresponding data in every server with the data in
the server where the command is used (including an empty hunt or collection),
then sync future changes, including clears. `v!gsync` controls each sync
separately or both together. Turning a sync on through the buttons also uses
the current server as the source; turning it off leaves the current copies in
place and future changes become server-specific. New servers are synced too.
Only current server members receive spawn pings.

For event quests, show Pokétwo's Showdown Tasks card and use **Helper On**.
`v!event` selects the first 1–5 or all incomplete catch quests and can pause
or stop the helper. Matching Pokémon are temporarily added to your collection
and removed as quests complete; existing collection entries are retained.
Event quest pings work across shared servers independently of collection-ping
mute settings, but reserved spawns are still suppressed. Gender cannot be
determined from the spawn image, so gender quests ping for potential matches;
only catches with the required gender advance them.

The helper advances recognized catch quests from Pokétwo confirmations it
observes. If catches occur while the bot is offline or outside its shared
servers, show the current Pokétwo task card again to refresh progress.

For Pokédex tracking, select a catch goal in `v!dexhelp` first (1 by default,
or 10, 100, 1,000, or 10,000). Reply to your Pokétwo Pokédex list with
`v!dex append`, then use Pokétwo's page arrows to import more pages in order.
Both missing and caught entries are supported. Entries already at or above the
goal are skipped; others retain their displayed catch count.
Tracking page edits lasts 30 minutes after the last page change or until the
bot restarts; unvisited pages are not imported. Already imported Pokémon stay
in the per-user, per-server queue across restarts and leaving or rejoining the
server, until the catch goal is reached or the queue is cleared. If page
tracking stops, reply with `v!dex append` again to continue importing.
`v!dexhelp` shows the active targets and lets you pause or resume dex pings,
cycle between the first 1, 2, 5, 10, or all available entries, and clear the
queue. Entries reserved through Vivillon are temporarily skipped without
being removed; they automatically return to their original place when the
reservation is cleared. Reservations are form-specific: an Alolan Meowth
reserve does not skip normal Meowth. Open settings update when reservations
change. Pokétwo catch
confirmations observed in that server advance the species' count, including
when pings are paused. Catches while the bot is offline or in other servers
cannot be observed; re-import a fresh Pokédex page to update queued counts.
Changing the goal also applies to the current queue and removes entries at or
above the new goal. If you increase the goal, re-import pages to add species
that were previously skipped or completed.
Dex tracking is separate from `v!cl` and breeding boxes; clearing it does not
remove manually added collection entries. Like other spawn pings, dex pings
are suppressed when a spawn is reserved.

Active incense counts expire automatically after 90 seconds without a Pokétwo
spawn in that channel. Override the inactivity window with
`INCENSE_INACTIVITY_SECONDS`.

The image encoder uses one CPU inference thread to reduce overhead, while
classification and focused-image checks remain enabled. Predictions for the
latest 1,024 byte-identical spawn images are cached in memory until restart.
`v!api` reports recent download, inference, Discord send, and response timings;
cached predictions count as inference time too. Actual speed depends on the
host and network.
`v!apislow` shows download, inference, Discord send, other, and total time for
the slowest of the latest 100 completed recognitions since restart. Other time
includes scheduling, response preparation, and any MissingNo pause and alert.
The timing starts when spawn handling begins, after message tracking. Spawn
images prefer the original URL; the resized media proxy starts after 0.2 seconds
if needed, and the first successful download is used.

The bot uses the Pokémon-named folders in `pokemon_images/training_data` to build
the recognition model. Rebuild it after changing the training images:

```bash
pip install -r requirements-train.txt
python tools/build_pokemon_model.py
python tools/build_pokemon_types.py
python tools/build_pokemon_names.py
python tools/build_pokemon_refinements.py
```

Store male Nidoran examples under `pokemon_images/training_data/Nidoran♂`;
`Nidoran` is the female class.

The source images are ignored by Git. Commit and deploy the generated model,
encoder, `pokemon_types.json`, `pokemon_sprite_ids.json`,
`pokemon_best_names.json`, `pokemon_aliases.json`, and `pokemon_species.json` files.

To teach the bot commonly confused Pokémon (Alolan Meowth/Rattata, Blipbug,
Ducklett, Greavard, Pancham, Pyroar, Gossifleur, Deerling seasonal forms, Luxray,
Pikipek, Smoliv, Finizen, Palafin, Hero Palafin, Squawkabilly plumage forms,
Shaymin, Tandemaus/Maushold/Family of Three Maushold, and Applin/Dipplin) after
adding images to their folders, rebuild the lightweight refinement file without
retraining. Arceus and Deerling forms also use a lower focused crop, and Electric
Silvally is checked for its yellow markings. Adding images alone does not update
the bot's recognition data:

```bash
python tools/build_pokemon_refinements.py
```

For Finizen and Palafin, recognition also checks the small pink/red mark to
distinguish their otherwise similar images.
For Psychic and Poison Silvally predictions, recognition checks their pink and
purple markings when the colors are clear; otherwise it keeps the model's guess.
Reported Smearguru, Venipede, Salandit, Trevenant, Kubfu, and Luxray images
also have reference matches for resized and compressed versions.
The new Angel chimecho event image is also a close-match reference.

Commit `pokemon_image_refinements.npz` afterwards.

## Installation

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd poketwo-naming-
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Create `.env` file**
   ```
   DISCORD_TOKEN=your_discord_bot_token_here
   ```

4. **Run the bot**
   ```bash
   python main.py
   ```

## Setup

### Create a Discord Bot

1. Go to [Discord Developer Portal](https://discord.com/developers/applications)
2. Click "New Application"
3. Go to "Bot" tab and click "Add Bot"
4. Copy your token and add it to `.env` as `DISCORD_TOKEN`

### Invite Bot to Server

1. Go to OAuth2 → URL Generator
2. Select `bot` scope
3. Select permissions: `Send Messages`, `Read Message History`, `Embed Links`
4. Copy and open the generated URL

For stolen-reserve reports, also allow the bot to read message history in the
catch channel and send messages in channel `1532512015703085147`.

## Bot Hosting

Deploy this bot to hosting platforms:

- **Railway** - https://railway.app
- **Render** - https://render.com
- **Replit** - https://replit.com
- **Heroku** - https://heroku.com

## Project Structure

```
poketwo-naming-/
├── main.py                  # Bot entry point
├── bot.py                   # Bot commands and logic
├── pokemon_suggestions.json # Name suggestion database
├── requirements.txt         # Python dependencies
├── .env                     # Environment variables (not committed)
├── .gitignore              # Git ignore rules
└── pokemon_names.json      # User saved names (generated at runtime)
```

## Example Usage

```
Pokétwo spawn
Bot:
Charizard 99.95%

```

## Contributing

Feel free to add more Pokémon and name suggestions to `pokemon_suggestions.json`!

## License

This project is open source and available under the MIT License.

---

**Made with ❤️ for Pokétwo players**

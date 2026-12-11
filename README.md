# BulletRemote v4.5 — Telegram দিয়ে PC Control
- **⏸️ Live auto-off (v4.5)** — Live refresh এখন **৫ সেকেন্ডে একবার**; একটানা **১০ মিনিট** কোনো button না চাপলে Live নিজে থেমে যাবে (Telegram rate limit বাঁচাতে), উপরে warning + **▶️ Resume Live** button আসবে। যেকোনো button/text চাপলেই ১০ মিনিটের timer আবার শুরু
- **🔎 Region Scan (v4.5)** — main card-এই button: screen-এর Top-Left/Top-Right/Bottom-Left/Bottom-Right/Top/Center/Bottom অংশ zoom করে নম্বরসহ দেখাবে, নম্বর চাপলে/typed করলে আসল জায়গাতেই click হবে; scan অবস্থায় live refresh-ও চলবে
- **🪟 Window Restore + 📊 Live Status (v4.5)** — Windows menu-তে আলাদা Restore button; More → Live Status-এ PC online, active window, CPU/RAM, last action
- **↕️ Timed Scroll + 🖱️ Mouse preset (v4.5)** — More → Scroll-এ 3/5/10 সেকেন্ড auto-scroll (Stop buttonসহ) আর Page Up/Down; Mouse Settings-এ Fine/Normal/Fast preset এক tap-এ
- **🎯 Desktop grid scan (v4.0)** — Desktop-এ শুধু grid-এর ঘর অনুযায়ী নম্বর: এক ঘরে একটাই marker, column ধরে উপর থেকে নিচে, duplicate আসার পথই বন্ধ; badge icon-এর উপরের কোণায়, নাম দেখা যাবে
- **🗜️ Compact menu (v3.9)** — সব keyboard সর্বোচ্চ ~৫ row, PC screen বড় দেখা যাবে; Mouse Pad শুধু দিক+Click+Double/Right/Drag, step/speed/scroll/zone Mouse Settings-এ; D-Pad-এর media/volume More Keys-এ; Apps/Windows/নামের list page আকারে
- **🎯 এক icon = এক নম্বর (v3.9)** — duplicate marker বাদ, নম্বর badge সরাসরি icon-এর উপরের কোণায়, নিচের নাম পরিষ্কার দেখা যাবে
- **🎯 Desktop সব icon (v3.8)** — Desktop folder-এর সব item list করে icon grid অনুযায়ী সাজানো হয়, তাই ডানদিকের column-সহ **প্রতিটা** icon/folder/file/app-এ নম্বর পড়বে; Recycle Bin/This PC-ও থাকবে। নম্বর ছোট **হলুদ badge**-এ কালো bold সংখ্যা, icon-এর পাশে সরু তীরসহ — icon আর নাম ঢাকবে না, স্পষ্ট পড়া যাবে
- **🆕 Update awareness (v3.6)** — নতুন version এলে নিজে থেকেই সামনে আসবে: main card-এর caption-এ **"🆕 New update arrived — vX.Y"** আর সবার প্রথমে **Update button**। যেকোনো button click-এ (সর্বোচ্চ ২ মিনিটে একবার, background-এ) আর প্রতি ৩০ মিনিটে নিজে check করে; আলাদা spam message আসবে না, update না করা পর্যন্ত banner থাকবে
- **🔴 Variable Refresh Live (v3.5)** — screen still থাকলে refresh প্রায় zero (শুধু ~১০ সেকেন্ডে একটা heartbeat; Settings-এ 8/10/15s), click/cursor move/window open হলেই **সঙ্গে সঙ্গে** screenshot, নড়তে থাকলে continuous live কিন্তু সর্বোচ্চ ২.৫ সেকেন্ডে একবার edit (movie চললেও Telegram API block খাবে না)। নিচের clock-এর second আর network speed meter ignore করা হয় — ওগুলোর জন্য আর প্রতি ২ সেকেন্ডে screenshot আসবে না
- **⚡ Shortcuts (v3.5)** — page আকারে ১০টা করে, সবচেয়ে বেশি ব্যবহারের আগে: Ctrl+V, Ctrl+C, Ctrl+Z, Win+V (clipboard), Ctrl+X/A/S, Alt+Tab, Win+D, Esc; Next page-এ Enter, Tab, Ctrl+F/T/W, Win+E/L, Alt+F4, Ctrl+Shift+Esc, PrtSc
- **🧭 Menu সাজানো (v3.5)** — প্রথমে Smart Scan (নম্বর দিয়ে navigate), তারপর Type Text, তারপর Shortcuts/Mouse/D-Pad; System/hardware/network info More-এর ভেতরে। Mouse glide আরও smooth
- **🎯 Smart Scan সম্পূর্ণ (v3.4)** — Desktop icon এখন Windows-এর নিজের ListView থেকে আসে, তাই **সব** icon/folder/file/app-এ নম্বর (ডানদিকের column-সহ, একটাও বাদ না)। নম্বর **হলুদ badge-এ কালো bold সংখ্যা**, icon-এর **পাশে** ছোট করে, তীরচিহ্ন দিয়ে — icon আর নাম পুরো দেখা যায়, ঢাকে না। Text field-এ নীল badge
- **🖱️ Smart Mouse Pad (v3.4)** — ৮ দিকে gesture glide, একই দিকে বারবার চাপলে speed বাড়ে, step size (Fine 5 → Huge 300) + glide speed (Slow/Normal/Fast) বেছে রাখা যায়, Drag Lock, Repeat ×3/×5
- **⏱ Live refresh Fast 2s (v3.4)** — সবচেয়ে দ্রুত নিরাপদ speed default; Settings থেকে Fast 2s / Normal 4s / Slow 8s বেছে রাখা যায়
- **🎯 Smart Scan পরিষ্কার, পড়া যায় (v3.2)** — file/folder row-তে একটাই নম্বর (নামের উপর), size/type/date column-এ নম্বর নেই, মোট ~৬০টার বেশি না, marker বড়। Scan view-তেই 🎮 D-Pad navigation button। Python project/bot একে অপরকে থামায় না — প্রতিটা আলাদা process, auto-kill নেই, Running Scripts থেকে আলাদা আলাদা stop
- **🎯 Smart Scan সবকিছু mark করে (v3.1)** — Desktop-এর প্রতিটা icon/folder/file-এ নম্বর পড়বে (আগে কিছু folder/file বাদ যেত)। Marker ছোট ও হালকা transparent, icon-এর উপরের বাঁ কোণে তীরসহ — icon আর নাম পরিষ্কার দেখা যাবে। Desktop icon-এর নম্বর type করলেই double-click হয়ে open হবে
- **🧹 একটাই master folder (v3.0)** — update সবসময় এই একই folder-এর ভেতরে হবে, নতুন version folder আর তৈরি হবে না। Desktop-এ পড়ে থাকা পুরনো `BulletRemote-v*` folderগুলো startup/update-এ নিজে delete হয়ে যাবে (শুধু আসল BulletRemote copy-ই মুছবে, তোমার নিজের file/folder কখনো না)। Backup-ও এখন master folder-এর ভেতরে `.backup/`-এ, শুধু সর্বশেষটা থাকবে
- **🎯 Smart Scan সহজ (v3.0)** — নিচে নামের লম্বা list আর নেই। Screenshot-এ সব জায়গায় নম্বর থাকবে; নিচে শুধু সবচেয়ে দরকারি **১০টা** button (Sign up / Log in / Search / address bar / Next / Close জাতীয়), Next/More চাপলে পরের ১০টা। অন্য যেকোনো জায়গায় click করতে screenshot দেখে **নম্বরটা type করে পাঠালেই** হবে (যেমন 22)
- **🚀 Apps scan (v3.0)** — PC-র সব app list-এ আসবে: Start Menu + Desktop icon scan করে, tap করলেই open (WhatsApp-সহ)। **🔄 Refresh Apps** চাপলে নতুন install করা app-ও add হবে। **🐍 Python Projects** আলাদা section — Desktop/Documents/home-এর যেসব folder-এ .py/main.py আছে, tap করলেই run হবে; Refresh-এ নতুন project আসবে
- **🔴/⚪ Live on/off (v3.0)** — main card-এই toggle। Live OFF করলে auto-refresh বন্ধ, শুধু screenshot mode: **📸 SS** button চাপলেই নতুন screen, আর যেকোনো click-এর পর নিজে থেকে নতুন screenshot আসবে। Setting মনে থাকবে
- **🎯 Smart Scan fix (v2.9)** — DLL সমস্যার মূল কারণটাই বাদ: এখন Windows-এর নিজস্ব UI Automation (comtypes) দিয়ে scan হয়, আলাদা DLL লাগে না। Update check-ও এখন cache এড়িয়ে সঙ্গে সঙ্গে নতুন version দেখবে
- **📦 Vendor folder fix (v2.7)** — package এখন project folder-এর ভেতরে `vendor/`-এ install হবে, তাই "installed but cannot import" আর হবে না; update-এ vendor folder মুছবে না
- **🎯 Full-Screen Smart Scan (v2.6)** — শুধু front window না, পুরো screen scan: সব খোলা window, popup/dialog (যেমন Chrome-এর "Restore pages?" bubble আর তার ✖ cross), notification আর taskbar-ও নম্বর পাবে। Foreground + popup সবার আগে, একবারে সর্বোচ্চ 96টা; অন্য window-র নম্বর চাপলে সেই window সামনে এসে click হবে
- **🧼 Aggressive chat cleanup (v2.6)** — bot-এর পুরনো message আর তোমার command/text message কাজ শেষে নিজে মুছে যাবে; প্রতি ~3 মিনিটে periodic cleanup-এ থাকবে শুধু live card + সর্বশেষ result। Settings-এ **Auto-clean chat ON/OFF** toggle (default ON); 48 ঘণ্টার বেশি পুরনো message Telegram মুছতে দেয় না
- **🔍 Zoom view (v2.3)** — Full/Top/Bottom/Left/Right/Center/Window-only, phone-এ screen বড় দেখা যাবে, setting মনে থাকবে
- **📱 This App (v2.3)** — front app অনুযায়ী menu: Browser (address/tab/back/reload/find/page zoom), Explorer (folder/new/rename/delete/copy-paste), অন্য app-এ window control + click by name
- **✅ বড় Enter/OK (v2.3)** — main card-এই, আর Type Text/search-এর পর Search/Enter এক tap-এ; Send text + Enter option-ও আছে
- **Reliability (v2.3)** — প্রতিটা action-এর result caption-এ, error হলে plain English + Retry button; main card মাত্র 12 button

- **🎯 Smart Scan (v2.4)** — phone-এর মতো touch navigation: button চাপলেই পুরো page scan হয়ে clickable জায়গাগুলোতে নম্বর বসবে (⚫ tap, ⚪ text field), নিচে সেই নম্বরের button — নম্বর চাপলেই ওই জায়গায় click, তারপর নিজে থেকে আবার scan। Field-এ tap করলে Type Text আসবে বড় Enter-সহ। একবারে 24টা, বেশি হলে More button

- **📦 Package fix (v2.5)** — comtypes ইত্যাদি install না হলে agent নিজে ঠিকভাবে install করবে (progress + fail হলে আসল কারণ Telegram-এ), Settings-এ **Fix / Install Packages** button; Smart Scan/Click by Name-এ package না থাকলে install হয়ে নিজে থেকেই চলবে

## যা যা পারবে
- **🪟 Windows menu (v2.2)** — খোলা window-র list, নাম চাপলেই সামনে আসবে; front window-র জন্য Minimize / Maximize / Close button (কোণার button-এর মতোই), Show Desktop, Task View; live card-এ front window-র নামও দেখা যাবে
- **📦 Auto-install (v2.2)** — কোনো package (comtypes ইত্যাদি) missing থাকলে agent নিজে install করে Telegram-এ জানাবে; হাতে pip চালাতে হবে না
- **👆 Click by Name আরও পরিষ্কার (v2.2)** — Buttons/Links/Fields group, window-র নাম, refresh, নামের অংশ লিখে search
- **🧭 Navigate (v2.2)** — এক tap-এ পুরো path: Chrome + address bar ready, Downloads/Desktop/Documents, browser tab control (new/close/next/prev), Explorer back/up/address
- **Live Control Card** — একটাই card: উপরে সবসময় live screen (প্রতি ৪ সেকেন্ডে refresh, Settings থেকে ৩-১০s), নিচে control button; menu বদলালেও screen হারায় না
- এক tap-এ app খোলা (Chrome/VS Code/Telegram ইত্যাদি auto-detect), script (.py/.js/.bat) run, browser quick button
- **Type Text, Keys pad, Mouse 3×3 pad, Power (Lock/Sleep/Restart/Shutdown)** — সব Telegram থেকেই
- Update-এর সময় download progress bar + step (Checking/Downloading/Installing/Restarting) দেখা যাবে
- App খোলা/বন্ধ, process দেখা ও বন্ধ করা
- Python (.py) / Node (.js) script run করা, result Telegram-এ
- Browser-এ URL খোলা, folder/file খোলা
- CPU/RAM/disk status, task log
- **Telegram থেকেই auto-update** — GitHub থেকে নতুন version নামবে, PC-তে git লাগবে না
- **Chat cleanup** — update/restart-এর পর আর /start দিলে পুরোনো bot message মুছে নতুন menu আসবে; Settings-এ **🧹 Clean Chat** button-ও আছে

## Setup (একবারই)
1. Telegram-এ @BotFather দিয়ে bot বানাও, token নাও
2. @userinfobot থেকে তোমার user ID নাও
3. PC-তে এই folder-এ terminal খুলে চালাও: `pip install -r requirements.txt`
4. চালাও: `python main.py` — প্রথমবার token আর user ID চাইবে, বসিয়ে দাও
5. Telegram-এ bot-কে /start দাও, menu আসবে
6. PC on হলেই নিজে চালু হতে: `install-startup.bat` একবার run করো (background-এ লুকিয়ে চলবে, window দেখা যাবে না)
7. Startup বন্ধ করতে: `uninstall-startup.bat`

## Update (Telegram থেকে)
1. Telegram-এ bot-এর menu থেকে **⬆️ Update** button-এ চাপ দাও (Settings-এর ভেতরেও আছে)
2. নতুন version থাকলে দেখাবে, confirmation button-এ চাপ দিলেই update শুরু
3. Agent GitHub repo `pobitradev/bulletremote` (branch `main`) থেকে নতুন code zip নামিয়ে বসিয়ে নিজে restart হবে, restart শেষে Telegram-এ confirmation message আসবে
4. Already latest হলে সেটাই জানিয়ে দেবে

নিরাপত্তা ব্যবস্থা:
- `config.json` (token/user ID) আর log file কখনো overwrite হবে না
- Update-এর আগে পুরোনো code-এর timestamp-সহ backup folder তৈরি হয় (install folder-এর পাশে)
- Download/extract fail হলে পুরোনো version-ই চলতে থাকে, agent বন্ধ হয় না
- `requirements.txt` বদলালে নতুন package নিজে install করার চেষ্টা করে

## Chat Cleanup
- Bot নিজের পাঠানো message-গুলোর ID মনে রাখে (`.bot_messages.json`, PC-তেই থাকে, GitHub-এ যায় না, update-এ overwrite হয় না)
- Update শেষে restart হলে পুরোনো menu/status message মুছে নতুন feature-সহ fresh menu আসবে; /start দিলেও একই হবে
- Settings → **🧹 Clean Chat** চাপলেও পুরোনো bot message মুছে নতুন menu আসবে
- শুধু bot-এর নিজের message মুছবে, তোমার পাঠানো message কখনো না

## Security
- শুধু তোমার user ID command দিতে পারবে
- Script run / process kill-এ confirmation button আসবে
- Token কাউকে দেবে না — token মানেই PC-র চাবি

## সীমাবদ্ধতা
- PC on + Windows login করা থাকতে হবে (lock screen-এ screenshot আসবে না)
- Live Preview আসলে ৫-১০ সেকেন্ডের slideshow (Telegram rate limit)
- **48 ঘণ্টার বেশি পুরোনো message Telegram bot দিয়ে মোছা যায় না** — cleanup-এ সেগুলো থেকে যাবে, হাতে মুছতে হবে

## v1.4 — Full On/Off Control (English)
You are always in control of the agent. Nothing runs that you cannot see or stop.

**From Telegram:** Settings → **🛑 Stop Agent** → confirm. The bot sends a goodbye message and exits cleanly. It will not respond again until you start it on the PC.

**From the PC (files in this folder):**
- `START.bat` — start the agent hidden in the background (you will get a "🟢 PC online" Telegram message)
- `STOP.bat` — stop this folder's agent only (uses `agent.pid`, never kills other Python programs)
- `STATUS.bat` — shows running/not running, PID, version, and folder path
- `install-startup.bat` — auto-start ON (hidden, when Windows starts)
- `uninstall-startup.bat` — auto-start OFF

**How to see where it runs from:** while running, the agent writes `agent.pid` (its process ID) and `status.txt` (version, start time, folder path) in this folder. Both disappear on a clean stop. If `STATUS.bat` says NOT RUNNING, it is not running — no guessing.

## v2.1 — Freeze fix + D-Pad + cursor marker
- Scripts run in background: menus/live screen never freeze; Scripts → Running Scripts → Stop.
- Red cursor marker drawn on every screenshot.
- D-Pad navigation (controller cross), fine mouse nudge, Click by Name (UI Automation).
- Shutdown icon fixed; Type Text shows step-by-step instructions.


## v4.6
- Fixed `pages` crash in scan flow.
- Desktop icon number tap double-clicks; Double toggle for Explorer files.
- D-Pad/mouse/keys keyboard preserved during live refresh.

## v4.7
- Final UX: two modes - Scan mode and Mouse mode (separate, no scan options in Mouse).
- Scan mode has NO number buttons: read the number on the screenshot and type it.
- Persistent bottom controls in Scan mode: Smart Scan, Region Scan, D-Pad, Type, Shortcuts.
- Tapping Region Scan inside a region first shows the FULL numbered screen, then region choices.
- Typed shortcuts: send `ctrl+v`, `ctrl+c`, `alt+tab`, `win+d` as a message and it presses on the PC (allowlist only).
- Main card: Smart Scan, Region Scan, Live/Screenshot, Type, Mouse, Shortcuts, Settings / More (update + settings inside).
- Update banner includes the changelog for the new version.

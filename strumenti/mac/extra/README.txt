SCN for Mac - how to install
============================

SCN is a free photo-scanner app by Critical Hit Club. You put photos, negatives or slides on the glass
of your scanner and press SCAN ALL: SCN finds every photo, scans it, straightens it and cuts it out.

You need: macOS 13.4 or newer (Apple Silicon or Intel). The video "How to install SCN" in this folder
shows every step below.


INSTALL (only once, about a minute)

  1. Double-click "Install SCN" (the file with the SCN icon).
     macOS stops it and says it could not verify it. This is normal: SCN is not notarized by Apple yet.
     Press Done.

  2. Open System Settings > Privacy & Security. Scroll down to "Security": you will see
     "Install SCN.command was blocked". Press "Open Anyway".
     In the window that appears press "Open Anyway" again, then confirm with your Mac password or Touch ID.
     The button stays there for about an hour. If you do not see it, do step 1 again.

  3. A small Terminal window opens and does the rest by itself: it copies SCN into Applications and
     opens it. If macOS asks whether Terminal may access your Downloads folder, press Allow.
     When it says "Done" the window closes by itself.

  4. The first time SCN opens, it asks where you want your scans (Desktop, Documents, Pictures,
     Downloads or another folder) and creates a SCANS folder there.

  From then on, open SCN from Applications (or Launchpad, or Spotlight) like any other app.
  You can delete the downloaded zip, "Install SCN", this README and the video.


IF SOMETHING GOES WRONG

  - macOS says "Install SCN" is DAMAGED and there is no "Open Anyway": the zip was sent through a chat
    app or AirDrop, which marks it differently. Download it again from its link with Safari or Chrome
    and start from step 1.
  - Always unzip first and double-click "Install SCN" from the unzipped folder, not from inside the zip.
  - Still stuck? Open your home folder (Finder > Go > Home), open the SCN folder and send us
    install.log, avvio.log and log.txt.


SCN works without internet once installed. It changes no system setting.
SCN is free software (GPL-3.0-or-later). Copyright (C) 2026 Critical Hit Club.

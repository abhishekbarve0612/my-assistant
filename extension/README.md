# Save to assistant (Chrome extension)

Saves the page you're reading, or the text you selected, into a workspace as a source. It
does the same job as the bookmarklet, without a pop-up window, and works on sites that block
bookmarklets. It runs only when you click it, press Alt+Shift+S, or right-click a selection.

## Install (Chrome, Edge, Brave, Arc)

1. Open `chrome://extensions` and switch on **Developer mode**.
2. Choose **Load unpacked** and pick this `extension` folder.
3. In the assistant, open Settings > Capture from the browser and choose **Set up the Chrome
   extension**. Copy the key.
4. Open the extension's options (right-click its icon > Options), check the address
   (`http://127.0.0.1:8000` on this Mac) and paste the key. Choose **Connect**.

To save: click the icon, check the preview, pick a workspace and choose **Save**. To save
only some text, select it and choose **Save selection to assistant** from the right-click
menu; it goes to the workspace you used last.

## What it reads and sends

Only the page you act on: its address, title and text (the selection, or the article, main
area or body text). It reads what you see, so pages you're signed in to work too. Requests
carry the capture key and never cookies. Revoke the key in Settings at any time.

Safari on iPhone can't load this extension, so keep the bookmarklet there.

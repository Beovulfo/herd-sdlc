Add a confirmation dialog to the shopping list in index.html (plain HTML, CSS and JavaScript in this repository, no
libraries, no build step; it must work when index.html is opened straight from disk).

- Pressing a "Delete <item>" button opens a dialog (role="dialog", aria-modal="true") titled "Delete <item>?", with a
  "Delete" and a "Cancel" button. The item is not removed yet.
- When the dialog opens, keyboard focus moves to "Cancel". While it is open, Tab and Shift+Tab move between its two
  buttons only.
- "Cancel" or the Escape key closes the dialog, keeps the item and puts focus back on the button that opened it.
- "Delete" removes that item from the list and closes the dialog; focus goes to the next item's delete button, or to
  the list's heading when no item is left after it.
- Only one dialog is ever open.

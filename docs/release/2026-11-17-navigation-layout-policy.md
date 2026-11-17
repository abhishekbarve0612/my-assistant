# Navigation behavior follows its layout

This correction supersedes the blanket More-dismissal behavior in the earlier
usability correction. The owner identified that an inline sidebar and an
overlapping popup require different behavior.

- Desktop Rooms: More retains expansion during navigation, outside clicks and
  Escape; direct secondary links reveal the selected destination. The owner can
  still explicitly fold the section with More.
- Desk and Companion: navigation, outside clicks and Escape dismiss the popup.
  Escape restores focus. Phone navigation remains transient in every style.
- The Rooms collapsed-sidebar preference no longer alters Desk or Companion.
- Counts do not shrink or wrap. Larger totals display 99+, with full accessible
  counts retained. Popup lists have bounded height and scrolling; Companion's
  list is anchored to remain within the viewport.

Verification: 171 test files / 812 tests pass; typecheck and production build
pass (existing large-chunk warning remains). Independent review found no
additional issues in this focused diff. Browser checks cover all three styles,
light/dark, 390/768/900/1440px widths, navigation/selection, outside clicks,
Escape, mobile sheets, theme transitions and counts 1/15/99/100/999. Geometry
checks verify single-line badges, no clipping and no neighboring-control
intersection, plus popup bounds. These are Chrome demo checks, not physical
phone or assistive-technology certification.

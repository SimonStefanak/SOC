# BookLog – project notes

## Before these notes started (2 – 23 Nov 2026)
*Prompt:* A recap of the work done before the notes began.
- Set the project up as a Django site on the local SQLite database, with 10,000 books, genres and series imported from the goodbooks-10k data.
- Built the **book page** from the design: cover, details, genres, catalog rating, shelf dropdown, start/finish dates, your star rating and heart, your review and other readers' reviews. Everything saves to the database; card controls save in the background.
- Built the **homepage**: "Currently reading" card with Mark as finished, "Finished this year" and "Favourite by genre".
- Added **search** (title, author, ISBN), the **To read** and **Finished** shelf pages with filters and sorting, and the **Calendar** page (month / week / day) showing reading spans as bars.
- Renamed the "Read" shelf to "Finished" and "Diary" to "Calendar"; added the site footer, the new logo (#D7DEDF) and a black browser-tab icon; lined the header up with the page content; made the footer black.
- Added a motion layer (`motion.css`, `site.js`): page cross-fades, covers gliding between pages, card lifts, star and heart pops, and a soft glow on gold elements.
- Book page: "More from [series]" carousel above the reviews, using the To read card style.
- Homepage: "Finished this year" became a carousel with dark slate cards; the "Currently reading" card got a review box, rating stars and a pale-blue heart that save in the background.
- Fixed the browser showing old CSS by adding version numbers to stylesheet and script addresses.
- Card titles are shortened: subtitles after ":" or " - " are dropped, and anything over 40 characters ends in "…".
- Fixed `runserver` after the project was moved (rebuilt the virtual environment).
- Noted that book descriptions are empty because the dataset has none; fetching them from Open Library / Google Books was offered but not built yet.

## 23 Nov 2026 · Liked page
*Prompt:* Make a page like "To read" and "Finished" for the books the user liked, called "Liked".
- New **Liked** page at `/liked/` showing every hearted book from any shelf, with the shelf name, the date it was liked and your stars on each card.
- Filters: date liked, genre; sorts: date liked, your rating, title, author.
- Added a `liked_at` date (migration 0005), set when the heart goes on and cleared when it goes off; existing likes got their last-changed date.
- "Liked" link added to the nav and footer.

## 23 Nov 2026 · Project notes PDF
*Prompt:* From now on, write short notes after every prompt and save them into a PDF.
- Created `notes/notes.md` (the notes), `notes/build_pdf.py` (turns them into a PDF) and `notes/BookLog-notes.pdf`.
- Installed `reportlab` (makes the PDF) and `pypdfium2` (previews it) into the project's virtual environment. They are note-taking tools only; the site doesn't use them, so they are not in `requirements.txt`.
- Added this recap of the earlier work, then one entry per prompt from here on.

## 25 Nov 2026 · Settings from environment variables, HTTPS
*Prompt:* Read SECRET_KEY, DEBUG and ALLOWED_HOSTS from environment variables (a local .env file), add STATIC_ROOT and HTTPS settings that switch on only when DEBUG is off.
- `config/settings.py` now reads `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` from the environment, with a small built-in `.env` reader (no new package). Real environment variables win over the file.
- DEBUG is off unless set; a missing secret key stops the site with a clear message instead of running with a weak one.
- New local `.env` (fresh secret key, DEBUG on, localhost) and a commit-safe `.env.example` template. `.env` and `staticfiles/` are git-ignored.
- `STATIC_ROOT = staticfiles/` for `collectstatic` (dry run found 137 files).
- With DEBUG off: http redirects to https, secure login/CSRF cookies, HSTS at 1 hour (adjustable), optional proxy header via `DJANGO_BEHIND_HTTPS_PROXY`.
- `check --deploy` still flags the console email backend (no email is sent by the site yet) and two HSTS options left off on purpose.

## 25 Nov 2026 · Log in and Create account pages
*Prompt:* Update the log in page and create a register page from the new design; "Forgot password?" should not go anywhere yet.
- Log in page rebuilt from the mockup: centred form, serif heading, "Forgot password?" next to the password label (deliberately inactive for now), "No account? Create one" link. A failed log-in keeps the username and shows one friendly error.
- New **Create account** page at `/accounts/register/`: email, username, password, confirm password, with the hints from the design; errors replace the hint under the field they belong to.
- `RegisterForm` (in `forms.py`) requires an email that no other account uses (any capitalisation) and applies Django's password rules (8+ characters, not too common, not all numbers, not like the username).
- After signing up the new account is logged in and taken back to where it came from (`?next=`), or the homepage. Off-site `next` links are ignored.
- Auth styles from the mockup replaced the old login styles in `style.css`; form fields rise in like the rest of the site.

## 25 Nov 2026 · Phone (responsive) design
*Prompt:* Code the smartphone version from the phone mockups and CSS.
- Below 760px the top bar keeps only the logo and avatar, and a fixed **bottom tab bar** takes over: Home, Search, To read, Calendar (instead of the mockup's "Diary"), Finished, with the current page highlighted. It sits above the iPhone home indicator.
- **Book page** reflows into the phone layout: small cover beside the title and genres, full-width shelf, dates and rating rows, heart on the far right, description clamped to one line with **More / Less** (only shown when a book has a description). Hint now reads "Your rating comes from the stars above."
- **Homepage**: compact "Currently reading" card (cover beside text, buttons across the card, review box hidden on phones), **See all** link next to "Finished this year", swipe-only carousels.
- **To read / Finished / Liked**: stacked filters, two cards per row. Search results also two per row.
- **Footer** collapses to three centred lines; calendar and log-in keep their phone rules.
- The old phone rules in `style.css` were replaced by one new phone section; tab bar stays still during page transitions and its icons press in when tapped (`motion.css`).
- Checked with headless Chrome screenshots (logged out and logged in). Open point: the **Liked** page has no tab, so on phones it is only reachable by URL.

## 26 Nov 2026 · Book page: shelf icons instead of the dropdown
*Prompt:* Apply the new book page design: the shelf dropdown becomes three icon buttons.
- The "Add to shelf / To read / Reading / Finished" dropdown is replaced by three icons under the cover: **+** Want to read, **open book** Reading, **tick** Finished. The active one is gold (with the gold glow); hovering shows a small label.
- At most one is on. Clicking the active icon takes the book off your shelf; if the book still has a rating, review, dates or heart, the server keeps it on a shelf (as before) and the matching icon lights up again.
- Saves in the background like the other card controls; a hidden `status` field carries the value, so the server code is unchanged (only the unused `status_choices` was removed from the view).
- The unliked heart outline is now pale blue (#cbf1f5) on the book page too; liked stays gold.
- Phone layout: the icon row takes the dropdown's place, 240px wide. Checked with desktop and phone screenshots.

## 26 Nov 2026 · Shelf icons redesigned
*Prompt:* Make the shelf icons look better, more consistent and easier to understand.
- Replaced the three mismatched icons (solid plus, solid book, thick tick, each nudged into place by hand) with one outline family drawn at the same size and line weight.
- Reused the site's own icons so they mean the same everywhere: **bookmark** = Want to read (as the To read tab), **open book** = Reading, **circle tick** = Finished (as the Finished tab).
- Each icon now has a small visible label underneath instead of a hover-only tooltip (works on phones too).
- Active shelf: gold icon and label on a soft gold pill, matching the phone tab bar's active style; hover shows a faint pill; the gold glow and the pop on click stay.
- On phones the row spans the full width. Checked with desktop and phone screenshots.

## 26 Nov 2026 · Shelf icons: back to bulky, made uniform
*Prompt:* Go back to the bulky first style with no text under the icons, but make all three the same size and thickness.
- Icons are again **plus** (Want to read), **open book** (Reading) and **tick** (Finished), with no labels underneath.
- All three are drawn to one rule: the same 24px box shown at 34px, the same 3px rounded stroke; the book's pages are filled so it stays bulky. No more hand-nudged offsets.
- The name appears in a small label above an icon on hover/keyboard focus; the active one is gold with the glow, the others light grey, white on hover.
- Checked with desktop (zoomed) and phone screenshots.

## 26 Nov 2026 · Calendar page: List view (the "Diary" design)
*Prompt:* Add the Diary design to the Calendar page, but keep the name Calendar.
- The Calendar page now has a header band with the title **Calendar** and a **List | Calendar** switch. "Calendar" is the existing month/week/day grid (still the default); "List" (`/calendar/?view=list`) is the new design.
- List view: **Reading now** first (gold, "Started 12 Nov · day 15"), then finished books grouped by the month they were finished, newest first. Each row: day and weekday, small cover, title and author, dates read with the number of days ("28 Oct – 6 Nov · 10 days", or "No start date"), your stars, a heart if liked, and a review icon that jumps to your review on the book page (new `#reviews` anchor).
- Phone: rows stack (stars, heart and review icon on one line). The mockup hides the List/Calendar switch on phones; it is kept so the month grid stays reachable.
- Fixed during testing: a misplaced `@login_required` that briefly broke the page and unprotected the calendar; the row template now loads its filters.
- Checked with desktop and phone screenshots; logged-out visitors are sent to log in.

## 26 Nov 2026 · Back to the shelf dropdown; "To read" is now "Want"
*Prompt:* Put the original dropdown back for the shelf on the book page, and rename every "to read" to "want".
- Book page: the three shelf icons are replaced by the original dropdown again (Add to shelf / Want / Reading / Finished), gold with the glow when it says Reading, saving on change. The icon styles and script were removed; the dropdown code is restored as it was.
- The shelf "To read" is now called **Want** everywhere: the dropdown, nav, phone tab bar, footer, the shelf page title, its empty message, the homepage button ("Your Want list") and the shelf name on Liked cards. Migration 0006 records the new label; stored data is unchanged.
- The page moved from `/to-be-read/` to `/want/`; the old address redirects there (filters kept), so bookmarks still work.

## 26 Nov 2026 · BookLog wordmark in the navbar
*Prompt:* New navbar CSS; only the logo should change.
- The top bar now shows the logo icon followed by the **BookLog** wordmark (32px, bold, white), as in the new navbar CSS. On phones the wordmark is hidden and only the icon shows, also as in that file.
- Only the logo changed. The other differences in the provided CSS (e.g. moving search into the phone top bar and hiding the avatar there, the old shelf-icon styles) were deliberately not applied.
- The logo link's accessible name is now "BookLog home". Checked with desktop and phone screenshots.

## 26 Nov 2026 · Wordmark with a full stop
*Prompt:* Add "." to the end of the BookLog wordmark.
- The navbar wordmark now reads **BookLog.** The footer's "BookLog" and the copyright line were left as they are.

## 3 Dec 2026 · Colour themes in profile settings
*Prompt:* Add an option in profile settings to change the site's colours, with three new variants; the current look stays the default. Light mode will follow later.
- **Edit profile** has a new **Colours** block with four picture cards: **Default** (the current dark look), **Lavender** (periwinkle on teal, navy buttons), **Steel** (blue-grey on pale grey, yellow buttons) and **Graphite** (grey on stone, teal buttons). Picking one recolours the page at once and saves it.
- The choice is stored per account (new `Profile` model, migration 0007, visible in admin) and applied on every page through `<html data-theme="...">` (context processor `books.context_processors.site_theme`). Logged-out visitors see the default.
- All theme colours live in the new `static/books/themes.css`: each theme is one block of `--t-*` colours, mapped onto the site's existing colour tokens. Text sitting straight on the light page backgrounds automatically switches to a dark "ink" colour. Adding light mode = one more block there plus one line in `Profile.Theme`.
- Fixed during testing: inherited text on the book page stayed light on the light backgrounds; themed sections now set their own text colour.
- Checked with screenshots of the homepage and book page in every theme, and the settings page.

## 3 Dec 2026 · Half-star ratings
*Prompt:* Let users rate in half stars.
- Your rating can now be 0.5 to 5 in half steps. Click the **left half** of a star for a half star, the right half for a whole one; hovering previews it. Clicking the same value again clears it. Keyboard: Enter on a star gives the whole star, the left/right arrow keys move by half a star.
- Works on the book page and on the homepage "Currently reading" card; both save in the background as before.
- Database: `UserBook.rating` is now a decimal (migration 0008); existing whole-star ratings were kept. The server only accepts half steps (3.3 or 5.5 are rejected with a clear message).
- Half stars also show on reviews, Finished/Liked cards and the Calendar list (those star displays already supported fractions). Ratings print as "4" or "3.5", never "4.0".
- The interactive star now has a gold layer on top of the outline that can show none, half or all of it, with the same glow and pop.
- Checked: saving and rejecting values, rendering, the project's 7 tests, and a zoomed screenshot of a 3.5 rating.

## 3 Dec 2026 · Half stars now show while hovering
*Prompt:* When hovering over the stars on the book page, only the half of the star under the mouse should fill.
- Bug fix: the hover preview always showed whole stars because the keyboard check also caught mouse movement (it looked at a click counter that is 0 for movement). Now only a keyboard "click" counts as keyboard, so hovering the left half of a star fills just that half, the right half fills the whole star.
- Fixed in both places with rating stars: the book page (`script.js`) and the homepage card (`home.js`).
- Checked in Chrome by simulating the mouse on the left half of the 2nd star: star 1 full, star 2 half, the rest empty.

## 3 Dec 2026 · Calendar is now the list only
*Prompt:* Remove the original (grid) calendar and keep only the list.
- The Calendar page now shows just the list (Reading now, then finished books by month). The month/week/day grid and the List | Calendar switch are gone.
- Old links such as `/calendar/?view=month` or `?view=list` still work and show the list.
- Removed the grid's code from `views.py`, its template part, its styles in `style.css` (including the phone rules and the per-book bar colours), its animations and glow in `motion.css`, its theme rules in `themes.css` and its auto-submit in `site.js`.
- Checked: every old calendar address returns the list, logged-out visitors are sent to log in, the 7 tests pass.

## 3 Dec 2026 · Rating colours: catalog white, personal orange
*Prompt:* Make all collective ratings on cards white and all personal ratings orange.
- **Collective (catalog) ratings are now white:** the "★ 4.3" on homepage and search cards and the "★ 4.4" on the series carousel cards. They no longer glow.
- **Personal ratings stay orange:** your stars on Finished/Liked cards, the profile's recent books and the Calendar list, plus other readers' stars on their reviews (these were already orange).
- Exception so nothing disappears: on light cards (search results, and the light homepage cards in some colour themes) the catalog rating uses the card's own text colour instead of white.
- Checked with screenshots of the homepage, search, the series carousel, the Finished page and the Lavender theme.

## 3 Dec 2026 · Shelf icons again (from the new mockup)
*Prompt:* Put the shelf icons from the new mockup on the book page.
- The shelf dropdown is replaced by three chunky rounded icons under the cover: **plus** = Want (left), **open book** = Reading (centre), **tick** = Finished (right). Light grey normally, gold with the glow when active; the name appears above an icon on hover.
- All three share one drawing rule: the same box and the same thick rounded line (3.8), so they carry the same weight; the book is drawn as an outline like in the close-up.
- Behaviour as before: clicking an icon saves that shelf straight away, clicking the active one takes the book off the shelf (kept on a shelf if it still has a rating, review, dates or heart).
- Removed the dropdown's styles, theme rules and script; on phones the icon row spans the width under the cover.
- Checked: saving each shelf, the 7 tests, and zoomed desktop + phone screenshots.

## 3 Dec 2026 · Bigger shelf icons
*Prompt:* Make the shelf icons bigger.
- The plus / open book / tick icons on the book page went from 32px to 44px (click area 44px to 56px), same thick rounded line. Checked on desktop and phone.

## 3 Dec 2026 · Bulkier plus and tick
*Prompt:* Make the plus and checkmark icons thicker/bulkier.
- The plus (Want) and tick (Finished) on the book page now use a heavier line (5 instead of 3.8); the open book keeps its outline weight. Checked with a zoomed screenshot.

## 3 Dec 2026 · Filters in the header row on list pages
*Prompt:* Edit all list pages so the sort/filters sit like in the new To-read mockup.
- On Want, Finished and Liked (one shared template) the filters panel now sits in the page header: title on the left, filters in the middle, book count on the right, all vertically centred.
- Below about 1100px wide the filters move to their own row under the title and count; on phones they stay full width, as before.
- Only the filter layout changed (the mockup's "Start reading" buttons and no-cover card were not part of this request).
- Checked with screenshots at 1440px, 1000px and phone width.

## 3 Dec 2026 · Undo: filters back below the header
*Prompt:* Undo the previous change.
- The list pages (Want, Finished, Liked) are back to the earlier layout: title and book count on one line, the filters panel underneath. Template and styles restored exactly as before.

## 4 Dec 2026 · Theme colours from the designer's palettes
*Prompt:* Use the provided hex palettes for the colour variants instead of the colours picked earlier.
- **Lavender** now uses 8FD9FC, 464BCB, 171947, 5259FF, 4AB5B5 (blue-violet panels on teal, navy buttons, light-blue cards with indigo text).
- **Steel** now uses B9BFC2, 2A414E, F2E408, 5A6C7A, 6C8495, 273943, 2D4C5D (blue-grey panels on pale grey, yellow buttons, dark slate text, light text in the footer).
- **Graphite** now uses E0DEDC, 070707, 00ADAE, 464646, ADACA8 (dark grey panels on stone, teal buttons, near-black text on light cards).
- One exception: in Steel the lightest palette colour is also the page background, so text fields use a lighter tint of it to stay visible.
- The footer now has its own text colour per theme (Steel's footer is dark while its nav text is dark too). The preview tiles on Edit profile use the new colours.
- Checked with screenshots of the homepage in all three themes, plus the Steel book page and settings page.

## 4 Dec 2026 · Smaller, wider book description
*Prompt:* On book pages, make the description text smaller and its container wider.
- Description text on the book page went from 22px to 18px (line height 30px to 28px).
- Its column is now up to 720px wide instead of 440px. The phone layout is unchanged (it was already full width).

## 4 Dec 2026 · Rating level with "Your rating", description cut with More
*Prompt:* Put the catalog rating at the level of "Your rating" and hide the excess description text with an option to unroll it.
- On desktop the catalog rating (score, stars, count) now sits at the bottom of the right column, level with the "Your rating" stars on the left.
- The description is cut to as many lines as fit above the rating (worked out in site.js on load and on resize) and ends in "…". A "More" link unrolls the rest; "Less" folds it back. Short descriptions that fit show no link.
- Phones keep the existing one-line description with More.
- Checked with screenshots of a short and a very long description, collapsed and expanded.

## 4 Dec 2026 · Fade on the cut description, clearer More
*Prompt:* Add a little fade at the bottom of the description and make the "More" link more noticeable.
- On desktop the last two visible lines of a cut description fade out towards the link (a mask gradient, so it works on every theme).
- "More" is now bold, slightly larger, in the strong text colour, with a small chevron that flips up when it turns into "Less". It underlines on hover.
- Phones are unchanged. Checked with a desktop screenshot.

## 4 Dec 2026 · Smooth unroll for the description
*Prompt:* Make the whole thing smoother, including the unrolling animation.
- "More" now unrolls the description with a height animation (soft ease-out, 320–700ms depending on how much text there is) and "Less" folds it back the same way; the rating below glides along with it.
- The bottom fade melts away as the text opens and comes back as it closes (an animatable CSS property, --desc-fade).
- Folding a long description while scrolled far down scrolls smoothly back to its start. Clicking again mid-animation reverses cleanly.
- Respects "reduce motion" (no animation then). The link's colour change and chevron flip are eased too.
- Checked by driving headless Chrome: height 336 → 2324px and back, fade 56px → 0 → 56px, and the text ends clamped again.

## 4 Dec 2026 · Navbar shows only the logo
*Prompt:* Remove the "BookLog" text from the navbar, keep it in the footer.
- The navbar now shows just the book-eye logo (it still links home and is labelled "BookLog home" for screen readers). The footer keeps logo + "BookLog".
- Removed the now-unused navbar wordmark styles.

## 4 Dec 2026 · No fade on descriptions that fit
*Prompt:* Books whose description doesn't overflow shouldn't have the fade.
- When the whole description fits above the rating, site.js marks it as fitting: no fade and no "More" link. If the window is resized so it no longer fits, the fade and link come back.
- The fade only starts animating after the page has measured the text, so short descriptions don't briefly fade out on load.
- Checked in headless Chrome: 'Salem's Lot (short) has no fade or link; A Man Named Dave (long) keeps both.

## 4 Dec 2026 · Search bar centred
*Prompt:* Align the search bar to the centre.
- On the Search page the search field + button (max 720px wide) and the "Search" heading are now centred, with 24px between heading and bar.
- Results below keep their normal left-aligned grid. Checked with screenshots at 1440px and phone width.

## 4 Dec 2026 · Search heading back on the left
*Prompt:* Keep the "Search" text on the left side.
- The "Search" heading is left-aligned again; only the search bar (field + button) stays centred. The 24px gap under the heading stays.

## 8 Dec 2026 · 404 and 500 error pages
*Prompt:* Add the 404 and 500 error pages from the mockup files.
- New books/templates/404.html: uses the normal site layout (nav, footer, phone tab bar) with "Go to home" and "Search books" buttons.
- New books/templates/500.html: a standalone page with only the logo, because Django renders it with no context. It uses no url tags or user data, so it can't crash itself.
- Added the error-page styles to style.css, plus phone rules: a smaller title, and no tab-bar padding on the 500 page.
- Two new tests check that the 404 page is used and that the 500 page renders. All 9 tests pass. You only see these pages when DEBUG is off.

## 8 Dec 2026 · DEBUG switched off locally
*Prompt:* Set DJANGO_DEBUG to off.
- .env now has DJANGO_DEBUG=False. It also has DJANGO_SECURE_SSL_REDIRECT=False, because with debug off the site would otherwise redirect to https, which runserver can't serve.
- With debug off, runserver no longer serves CSS, JS or images, so start it with `python manage.py runserver --insecure` to keep the styling.
- The custom 404 and 500 pages now show instead of Django's yellow debug page.

## 8 Dec 2026 · Diary list upgraded to the new mockup
*Prompt:* Upgrade the diary (Calendar page list) to the new diary_1 mockup.
- Rows are now: day | cover | book | your review (up to 3 lines) | dates | rating. Clicking the review opens the book's reviews.
- Rating is now compact: one gold star with your number (e.g. 3.5) and a heart if liked. It replaces the 5-star row, the separate heart column and the review icon. The hearts line up in one column.
- A row with no rating and no heart lets its dates run to the right edge. A row with no review gives the title the review's space.
- The column headings are just "Day" and "Book". The list and its heading share a wider 1240px column. Rows above a month heading no longer draw a double line.
- Phone: the review is hidden; the row stacks title, dates, then star + number + heart.
- I kept the page title as "Calendar" and left out the List/Calendar switch, since the month-grid view no longer exists. Checked in headless Chrome at 1440px and 390px; all 9 tests pass.

## 8 Dec 2026 · Grey review bubbles
*Prompt:* Make my review grey once it's saved, and make all review bubbles grey (book page mockup).
- Other readers' reviews are now grey (slate) bubbles with light text: the name in white, the date muted, the stars still gold.
- Your saved review shows as the same grey bubble. Clicking into it brings back the light edit box. If you change the text without saving, it stays light so you can see it isn't saved yet.
- A new "New review" link next to "Save review" (shown once you have a review) empties the box. Saving then replaces your old review, since there's one review per book.
- Once a review is saved, the "Your rating comes from the stars above" hint is left out, as in the mockup.
- Homepage "Currently reading" card: the review box turns grey when you click away (it autosaves).
- Colour themes: the bubbles use the page-background text colours, so they stay readable. Checked with screenshots, both as the reviewer and as another reader; all 9 tests pass.

## 8 Dec 2026 · Book description full width
*Prompt:* Make the book description go all the way to the edge of the page.
- Removed the 720px width limit on the book description, so on desktop it now runs to the right edge of the page column (where the reviews end).
- The "More" / fade behaviour works the same; the wider text means fewer lines, so it gets cut less often. Phone is unchanged. Checked with a screenshot at 1440px.

## 8 Dec 2026 · Currently-reading review box on the right
*Prompt:* Move the review and rating part of the currently-reading card so it aligns right.
- On the homepage card, the review box + rating row are now pushed to the card's right edge. The free space opens up between the book text and the review, instead of sitting empty at the right.
- Checked at 1440px. On narrow laptop widths (~900px) there is no free space, so nothing moves. There, "Mark as finished" / "Book page" wrap onto two lines, which was already the case before. Phone is unchanged (the review box is hidden there).

## 8 Dec 2026 · Review labels and stars right-aligned on the homepage card
*Prompt:* On the currently-reading card, align "Your review", "Your rating" and the stars + heart to the right.
- The "Your review" and "Your rating" labels, the star row with the heart, and the "Saved" note now line up with the review box's right edge.
- On this card the heart no longer rises above the star row (it would have covered the right-aligned "Your rating" label). The card is a few px taller because of it.
- Checked with a screenshot at 1440px. Phone is unchanged (the review box is hidden there).

## 8 Dec 2026 · Undo: review labels and stars back on the left
*Prompt:* Go back (undo the right-aligned labels and stars).
- "Your review", "Your rating", the stars + heart and the "Saved" note are back on the left of the review column. The heart again rises slightly above the star row.
- The review box itself stays pushed to the right edge of the card (the change before that one is kept).

## 8 Dec 2026 · Currently-reading card: content centred
*Prompt:* Undo the earlier change too, and centre the whole card.
- The review box is no longer pushed to the card's right edge (that change is undone).
- The cover, the book text and the review box now sit together in the middle of the "Currently reading" card, with equal empty space on the left and right.
- Checked with a screenshot at 1440px. Phone is unchanged (that layout always fills the card).

## 8 Dec 2026 · Currently-reading card hugs its content
*Prompt:* Make the card hug its content.
- The "Currently reading" card is now only as wide as its cover, text and review box, and sits centred on the page.
- The text column keeps its 312px, so "Mark as finished" / "Book page" stay on one line. The review box has a set 401px width, so the card knows how wide it is. On narrower screens the review box is what shrinks.
- Phone keeps the full-width card. Checked with screenshots at 1440px, 900px and phone width.

## 8 Dec 2026 · Currently-reading card: columns line up
*Prompt:* Align the review/rating section better with the left section so it doesn't look broken.
- All three parts of the card now share the cover's top and bottom edges. The title and "Your review" start level with the cover's top. The buttons and the stars + heart rest on its bottom edge.
- The review text box grows to fill the height in between (at least 72px).
- The "✓ Saved" note now appears at the right end of the star row instead of under it, so it doesn't push the stars up.
- The new title/button spacing is desktop-only; phone is unchanged. Checked with screenshots at 1440px (with and without "Saved" showing) and at phone width.

## 8 Dec 2026 · New layout for the Want / Finished / Liked lists
*Prompt:* Use the new "To read" mockup for all the lists.
- Header: the title on the left, the book count on the right, a thin rule under both.
- Filters: one row of three dropdowns on the right, between two rules, with no dark panel and no visible labels. The labels are still there for screen readers. The date dropdown now reads "Date added" / "Date finished" / "Date liked" when no date filter is set.
- Cards: a full-width gold button along the bottom. Books on "Want" get "Start reading", books you're reading get "Mark as finished". Finished books have no button and keep their stars. On Liked, each card gets the button that fits its shelf.
- New start_book view (/book/<id>/start/): shelf -> Reading, start date -> today. It (and "Mark as finished") returns to the list you clicked on, filters included. It only redirects to addresses on this site.
- 4 new tests (button shown, start reading works and returns, other-site redirect ignored, needs POST). All 13 pass. Checked with screenshots of all three lists at 1440px and phone width.

## 8 Dec 2026 · "Reset filters" link on the lists
*Prompt:* Add a link or button to reset the filters.
- Want / Finished / Liked: a "Reset filters" link now sits just left of the dropdowns. It appears only when a date or genre filter or a non-default sort is set, and goes back to the plain list.
- Phone: the link sits on its own line under the dropdowns, on the right.
- The view passes a new "customised" flag for this. 2 new tests (no link on the plain list; link shown with a filter or with a sort); all 15 pass. Checked with screenshots at 1440px and phone width.

## 8 Dec 2026 · Profile pictures (how they work)
*Prompt:* Make profile pictures possible, and explain carefully how it works and what was added to the code.

### What you can do now
- On Edit profile, click "Change profile pic", pick a photo, and it is saved straight away (no extra button to press). A "Remove picture" link appears once you have one.
- Accepted: JPG, PNG, WebP or GIF, up to 5 MB. The picture is cropped to a square from the middle, so put the important part in the centre.
- Your picture then shows in four places: the round avatar in the top bar (every page), the big circle on your profile, the preview on Edit profile, and a small circle next to your name on reviews other readers see.
- If something is wrong (not a picture, too big), Edit profile shows a red message under the picture and nothing is saved.

### The big idea: static files vs. media files
Until now, every file the site served was a *static* file: CSS, JavaScript and the logo. They are written by us, ship with the code and never change while the site runs. Profile pictures are different: readers upload them while the site is running. Django calls those *media* files and keeps them apart.
- `MEDIA_ROOT` (settings.py) is the folder on disk where uploads are stored: `media/` next to manage.py. It is created automatically the first time someone uploads a picture.
- `MEDIA_URL` is the web address prefix for them: `/media/`. A file at `media/avatars/3/9f2c…webp` is reached at `/media/avatars/3/9f2c…webp`.
- `media/` is in .gitignore: uploads are data, like the database, not code. Back it up together with db.sqlite3.
- The database does not store the image itself. The new `avatar` column on the Profile table only stores the file's path as text, e.g. `avatars/3/9f2c….webp`. An empty value means "no picture".

### The journey of one picture, step by step
- 1. The browser sends the file. A normal form can only send text, so the picture form has `enctype="multipart/form-data"`, which lets it carry a file. The real file input is hidden (`sr-only`); the gold "Change profile pic" button is its label, so clicking the button opens the file picker. site.js submits the form as soon as a file is chosen. Without JavaScript, a plain "Upload" button shows instead.
- 2. Django receives it. Uploaded files arrive in `request.FILES` (not `request.POST`). The `edit_profile` view sees the hidden field `form=avatar` and hands the file to `AvatarForm`.
- 3. The file is checked and rebuilt (books/avatars.py, `make_avatar`). This is the important part; see the next section.
- 4. It is saved. `profile.avatar.save(...)` writes the finished image into MEDIA_ROOT under a new random name and puts that path into the database. If you had an older picture, its file is deleted right after.
- 5. It is shown. On every page, the context processor (books/context_processors.py) looks up your Profile once and gives the templates `my_avatar_url`. The templates show `<img src="{{ my_avatar_url }}">` when it's set, and the outline placeholder icon when it isn't.
- 6. The browser fetches `/media/avatars/…webp` and Django sends the file (see "Who serves /media/" below).

### Why the upload is rebuilt instead of stored as it is
Storing whatever someone uploads and showing it to other people is one of the classic ways websites get hurt. So the original file is never kept. `make_avatar()` uses Pillow (the standard Python image library) to:
- Check the size first: anything over 5 MB is refused before it is even opened.
- Open it as an image. If Pillow can't read it as JPEG, PNG, WebP or GIF, it isn't a picture (for example a script renamed to .jpg), so it is refused. The file name and the type the browser claims are not trusted at all.
- Check the pixel count before unpacking: at most 40 million pixels. A tiny file can claim to be gigantic (a "decompression bomb") and eat all the server's memory when unpacked. This stops that.
- Turn it the right way up. Phones often store photos sideways plus a note "rotate me" (EXIF orientation); that note is applied.
- Crop the largest centred square and shrink it to 256 × 256 pixels.
- Save a brand-new WebP file from just the pixels. Everything that isn't pixels is gone: GPS location, camera model, date taken, hidden extra data. A 12-megapixel phone photo ends up around 10–20 KB, and every avatar is the same size and format.

### Random file names
`avatar_path()` in models.py names every picture `avatars/<user id>/<random 32 characters>.webp`. The uploader's own file name is thrown away, so it can't clash with another file, can't contain tricks like `../`, and can't be guessed. Because a new upload gets a new name, browsers never keep showing an old cached picture.

### Cleaning up files
Deleting a database row does not delete the file it points to, so this is handled explicitly:
- New picture uploaded: the old file is deleted right after the new one is saved.
- "Remove picture": the file is deleted and the column is emptied.
- Account deleted: deleting the user also deletes their Profile row. A small signal handler in models.py (`delete_avatar_file`, run on Django's `post_delete` signal for Profile) then deletes the picture file. Nothing is left behind in media/.

### Who serves /media/ (development vs. a real server)
- With DEBUG off (as we set it earlier), Django doesn't serve uploaded files by itself. A new setting `SERVE_MEDIA` decides whether Django should. It is read from `DJANGO_SERVE_MEDIA` in .env. I set it to True in your .env, so pictures work with runserver.
- config/urls.py adds the `/media/<path>` address only when SERVE_MEDIA is on. It uses Django's `serve()` view, which only ever reads files inside MEDIA_ROOT.
- On a real server, leave it off and let the web server (nginx, Apache, or the hosting's "static/media files" setting) hand out the media/ folder at /media/. That's faster, and it's what Django recommends. .env.example explains this.

### Files added or changed
- books/avatars.py (new): `make_avatar()`, the check-and-rebuild step, with the limits at the top (size, pixel count, formats, 256 px).
- books/models.py: new `avatar` field on Profile, `avatar_path()` for the random names, and the `delete_avatar_file` clean-up handler.
- books/migrations/0009_profile_avatar.py (new): adds the column to the database (already applied with `migrate`).
- books/forms.py: new `AvatarForm`. Its `clean_avatar()` runs `make_avatar()`, so a valid form already holds the finished picture.
- books/views.py: `edit_profile` handles two new actions, `avatar` (upload) and `avatar-remove`. The book page also loads each reviewer's profile in the same query (`select_related("user__profile")`), so the pictures add no extra database queries.
- books/context_processors.py: besides the theme, it now gives every page `my_avatar_url` (still one small query).
- Templates: base.html (top-bar avatar), profile/index.html and profile/edit.html (big circle; upload and remove forms), book/index.html (small picture beside each reviewer's name).
- style.css: pictures fill their circle; the small review avatar; the upload button, hint and "Remove picture" link. site.js: upload as soon as a file is picked.
- config/settings.py: `MEDIA_ROOT`, `MEDIA_URL`, `SERVE_MEDIA`. config/urls.py: the /media/ address.
- admin.py: the picture is shown but read-only in the admin, because an upload there would skip the safety step.
- requirements.txt: added `Pillow==13.0.0` (it was installed, but not listed, so a fresh install would have missed it). .gitignore: `media/`. .env: `DJANGO_SERVE_MEDIA=True`. .env.example: notes on that setting.
- notes/build_pdf.py: understands `###` sub-headings (used in this entry).

### Tests (6 new, 21 in total, all passing)
- A real photo with hidden camera data comes out as a 256 × 256 WebP with the camera data gone, stored under avatars/<id>/, and its address appears in the top bar.
- A text file pretending to be a .jpg is refused with a friendly message, and nothing is saved.
- A file over 5 MB is refused.
- Uploading a second picture deletes the first file; "Remove picture" deletes the file; deleting the account deletes the file.
- The tests write pictures into a temporary folder, never into the real media/.

### Good to know
- No cropping tool yet: the picture is always cut from the middle. A drag-to-crop step could be added later.
- I checked everything with screenshots: top bar, profile, Edit profile, and a review seen by another reader. Your real account was not changed: the test picture was added inside a database transaction that was then rolled back.

## 8 Dec 2026 · Currently-reading card edge to edge again
*Prompt:* Make the currently-reading card full width again, without changing anything else about it.
- The card spans the page column again (no longer shrink-to-fit). Its content (cover, text, review box, alignment) is unchanged and stays grouped in the middle of the card.
- Phone unchanged. Checked with a screenshot at 1440px.

## 8 Dec 2026 · Currently-reading card content on the left
*Prompt:* Align the card's content to the left.
- The cover, text and review box now start at the card's left edge (they were centred); the free space is on the right. The card stays full width; nothing else changed.
- Checked with a screenshot at 1440px. Phone unchanged.

## 8 Dec 2026 · Reviews limited to 3000 characters
*Prompt:* Set the review limit to 3000 characters.
- Reviews can now be at most 3000 characters, on both the book page ("Save review") and the homepage card (autosave). The limit is checked on the server, so it can't be bypassed, and the text boxes carry maxlength="3000", so typing simply stops there.
- The number lives in one place: `REVIEW_MAX_LENGTH` in books/forms.py. The templates get it through the context processor (`review_max_length`).
- New `clean_review()` helper (forms.py), used by both save paths. It turns Windows-style line breaks (\r\n, which browsers send) into a single \n before counting. Otherwise a review the browser allowed at exactly 3000 characters could be refused for having line breaks.
- Too long: the book page shows the usual red message ("Reviews can be up to 3000 characters (this one has N)"), and the homepage card shows it in place of "✓ Saved". Nothing is saved.
- No database change was needed (the column has no length of its own). No existing review was over the limit.
- 4 new tests (3000 with line breaks accepted, 3001 refused, same limit on the homepage autosave, maxlength on the box); all 25 pass.

## 8 Dec 2026 · Character counter under the review box
*Prompt:* add a character counter under the review box.
- Under the review box on the book page and on the homepage "Currently reading" card there is now a small line like `6 / 3,000`. It sits on the right, in small muted text.
- The counter **turns gold** in the last 10% (2,700 characters and up) and **red** at the 3,000 limit, where the box's `maxlength` stops any more typing.
- **How it works:** the template has an empty `<p class="char-count" data-count-for="review">`. `site.js` finds each one, reads the `maxlength` of the box it points to, and rewrites the text on every `input` event. Clicking "New review" empties the box from script, which fires no `input` event, so the counter also refreshes after that click.
- The textarea has `aria-describedby` pointing at the counter, so screen readers read the count along with the box.
- Without JavaScript the counter is hidden (`.js .char-count`), so an empty line never shows up.
- The browser counts a line break as 1 character, the same as the server after `clean_review` turns `\r\n` into `\n`, so the counter and the server agree on the limit.
- Files: `book/index.html`, `home/index.html`, `site.js`, `style.css` (the spacing above the buttons now follows the counter), plus a new test (26 tests pass).

## 8 Dec 2026 · One-row genres and books, phone profile header
*Prompt:* keep "Favourite by genre" to one row on every screen size, show only one row of books in "Recently read" on the profile, and make the top of the profile look right on small screens.
- **Favourite by genre (homepage):** the list got the class `chips--one-row`. The list is exactly one chip tall (`max-height` 44px, 32px on phones) with `overflow: hidden`, so a chip that would wrap onto a second row is cut off whole, never by half. On a phone you see as many genres as fit, most-read first.
- The chips now **fade in** in place instead of rising from below, so they never look clipped while the entrance animation plays.
- **Recently read (profile):** the grid has a fixed column count that changes with the screen width: 6 columns, then 5 below 1100px, 4 below 900px, 3 below 760px and 2 below 480px. Cards that would start a second row are hidden with `li:nth-child(n + cols+1) { display: none }`.
- Hiding cards with `nth-child` (rather than clipping with overflow) means the hover lift and shadow of the cards are never cut off.
- **"See all"** is now shown whenever there are finished books, because on smaller screens some of the six are hidden and the full list is on the Finished page.
- **Profile header on phones:** it is now one centred column: picture (96px), name, the two numbers, then the Edit button (moved last with `order: 1`). Before, the Edit button floated at the far right and the stats sat on their own left-aligned line. Desktop is unchanged.
- Files: `home/index.html`, `profile/index.html`, `style.css`, `motion.css`.

## 8 Dec 2026 · New "Want" icon on the book page
*Prompt:* replace the plus (add to Want list) with a "list with a plus" icon.
- Under the cover on the book page, the **Want** button now shows a list-with-plus icon instead of a plain plus: three list lines, the top one short, with a small plus to its right. It reads as "add to a list".
- It is a single SVG `<path>` (`M3 5.5h9 M3 12h18 M3 18.5h18` for the lines, `M18 2.5v6 M15 5.5h6` for the plus), drawn with the same rounded stroke as the book and tick icons next to it, so the gold "active" colour and hover still work with no extra code.
- The lines are close together, so this icon uses a lighter stroke (3.2) than the tick (5); otherwise the three lines would merge into a block.
- Files: `book/index.html`, `style.css`.

## 8 Dec 2026 · Want icon: plus no longer touches the lines
*Prompt:* change the icon so the plus isn't touching the other lines.
- The round line ends add half the stroke width to every line, so the plus's bottom end was almost touching the middle line.
- The fix spreads the three lines further apart (y = 4.5 / 12 / 19.5), makes the plus smaller (arms 2.5 instead of 3), moves it up to the top line, and shortens the top line to 7 units. There is now a clear gap around the plus.
- New path: `M3 4.5h7 M3 12h18 M3 19.5h18 M18 2v5 M15.5 4.5h5`.
- File: `book/index.html`.

## 10 Dec 2026 · Looking at a new dataset (UCSD Goodreads Book Graph)
*Prompt:* would it be hard to switch to the dataset in Downloads/new dataset?
- The files are the **UCSD Goodreads Book Graph** (Wan & McAuley, 2018): books (2.1 GB gzipped, about 2.36 million editions), works (1.52 million), authors and series, one JSON object per line.
- **Same era as goodbooks-10k:** it was collected in 2017, so it adds many more books but no newer ones.
- **How many books by popularity** (counted from the works file): about 88,000 have 1,000 ratings or more, 23,000 have 5,000 or more, and 12,000 have 10,000 or more.
- **What carries over:**
  - It uses the same Goodreads ids and cover links (images.gr-assets.com) as the current data.
  - Its `popular_shelves` are the same kind of user tags the current genre list (`GENRES`) already maps, so that list can be reused.
  - Descriptions are included, so `import_descriptions` would no longer be needed.
- **What has to be new:**
  - The books file holds editions, so the import has to keep one edition per work (the work's `best_book_id`).
  - Author names come from a separate file, joined on `author_id`.
  - Ratings come from the works file (all editions added together).
  - The 2 GB file has to be read as a stream, line by line, never loaded into memory.
- **Existing shelves and reviews** can be moved across by matching on `work_id`, which goodbooks-10k also has.
- **Licence:** the dataset is for academic, non-commercial use and must be cited, which is fine for SOC. Credit it on the Data sources page.
- Nothing was changed yet. The next step is to decide the size cut-off and whether to keep the current shelves.

## 10 Dec 2026 · Switched the catalogue to the UCSD Goodreads Book Graph
*Prompt:* switch to the new dataset: keep books with 1,000+ ratings (about 88,000) and move the existing shelves to the matching new books.

### Result
- The catalogue grew from **10,000 to 87,917 books** (plus 14,230 series and 256,922 book-genre links).
- All 20 books on shelves were found in the new data. Every shelf entry, rating, heart and review stayed attached (23 entries, 5 reviews).
- Search is still quick: about 0.2 s for "dune", "tolkien" or "harry potter" over all 88,000 books.
- The footer now credits the dataset: *UCSD Goodreads Book Graph (Wan & McAuley, 2018)*. The licence asks for this citation, and use is academic and non-commercial.

### How the import works (`python manage.py import_book_graph --dir <folder>`)
- **Works vs editions:** Goodreads stores a book in two layers. A *work* is the book itself ("Dune"). An *edition* is one printing of it (the 1990 paperback, the German translation...). The dataset has 1.5 million works and 2.36 million editions.
- **Step 1, works file:**
  - Keeps the works with at least `--min-ratings` ratings (default 1,000), which is 88,219 works.
  - Remembers each work's *best edition* (`best_book_id`, the one Goodreads shows by default).
  - Remembers the work's totals across all editions, used for the "catalog rating" and "545k catalog ratings".
- **Step 2, books file (2 GB compressed):**
  - The file is read **line by line** and never loaded whole.
  - To stay fast, a regular expression first pulls the edition id out of the raw text. Only the ~88,000 wanted lines are parsed as JSON; the other 2.27 million are skipped.
  - From each wanted edition it keeps: title, main author (the first author without a role like "Illustrator"), description, ISBN, language, cover and the readers' shelves.
- **Cover fallback:**
  - About a third of the best editions only have Goodreads' "no photo" picture.
  - While reading, the import also remembers, for every wanted work, the most-rated *other* edition that has a real cover, and uses it when needed.
  - This cut books without a cover from 32,453 to 10,839. Among books with 10,000+ ratings, it went from 3,834 to 251.
- **Step 3, authors file:** looks up the names of the needed `author_id`s.
- **Step 4, database:** all in one transaction, so if anything fails nothing is changed.
  - A book already in the database *and* in the new data is **updated in place**. It keeps its id, so `UserBook` rows (shelves, ratings, reviews) stay attached and old links like `/book/123/` keep working.
  - A book on somebody's shelf but not in the new data would be kept as it is. (There were none.)
  - Every other old book is deleted, and the new books are added.
- **Genres:** the same 32-genre list as before (`GENRES` in `import_books.py`). It is now worked out from each book's `popular_shelves` (shelf names readers gave it, like "fantasy" or "ya"). Synonyms add up, and the top 3 are kept.
- **Series:** as before, parsed from the title: "Dune Messiah (Dune Chronicles, #2)" becomes series "Dune Chronicles", position 2.
- **Descriptions:**
  - Sentences glued together ("Mars.Now") are split with the same fix the old import used.
  - A line break after the end of a sentence becomes a paragraph gap.
  - Other line breaks, like poem lines, stay single.

### How the old books were matched: the new `goodreads_work_id` field
- `Book` got a new field, `goodreads_work_id` (migration `0010_book_work_id`). Both datasets know a book's work id, so it is the reliable way to say "this old row is that new book". The edition ids can differ between the two datasets.
- The old books didn't store it, so the import first fills it in from goodbooks-10k's `data/books.csv`.
- A new `source` value, `book_graph`, marks books from this dataset.

### Problems met on the way
- **"too many SQL variables":** SQLite refuses a query with more than about 32,000 values in an `IN (...)` list. Matching books by 88,000 work ids is therefore done in Python, and long id lists are sent in batches of 900.
- **Very slow second run:**
  - Django's `bulk_update` writes one huge `CASE WHEN id=1 THEN ... WHEN id=2 ...` per 500 rows, and SQLite crawled through it when all 88,000 books were updates. It took over 10 minutes and was stopped.
  - It was replaced by one plain `UPDATE ... WHERE id = ?` per book, sent together with `executemany`. A full run now takes about 2.5 minutes.

### Safety
- Before the switch, the database was copied to `data/db-backup-before-book-graph.sqlite3`. To go back, stop the server and copy it over `db.sqlite3`.
- Running the import again is safe: books are matched by work id and updated, not duplicated.
- New test: `BookGraphImportTests` runs the import on three tiny `.json.gz` files. It checks that a shelved book keeps its id and review, an unused old book is deleted, a book under the ratings limit is skipped, the main author is not the illustrator, the series is parsed, and the cover fallback works. 27 tests pass.
- Files: `books/management/commands/import_book_graph.py` (new), `books/models.py`, migration `0010`, `base.html` (footer), `books/tests.py`.

## 11 Dec 2026 · Brute-force protection: options
*Prompt:* what do you suggest for brute-force prevention?
- **Where a password is checked today:**
  - the login page (`/accounts/login/`, Django's built-in view),
  - the admin login (hidden URL from `.env`),
  - the "change password" and "delete account" forms on Edit profile (these ask for the current password).
- **Nothing limits wrong guesses yet.** What already helps:
  - Django stores passwords with PBKDF2 (slow to crack if the database leaks).
  - Registration enforces the password rules (8+ characters, not a common password).
- **Option A, django-axes** (the usual Django package):
  - Records every failed login in the database and locks out after N failures, for the login and the admin.
  - Comes with an admin page of attempts and lockouts.
  - One dependency and a few lines in settings.
- **Option B, own small limiter** (about 60 lines, no new package):
  - Counts failures in Django's cache per IP address and per username + IP pair, and blocks with "Too many attempts, try again in N minutes".
  - Easy to explain in the SOC write-up, and also covers the change-password and delete-account forms.
- **Lockout by username + IP rather than by username alone,** so an attacker can't lock a real user out just by typing their name wrong 5 times.
- Nothing was changed yet.

## 11 Dec 2026 · Is django-axes enough?
*Prompt:* will django-axes be enough?
- **Yes for the parts that matter:** axes watches every login that goes through Django's `authenticate()`, which covers the login page and the admin login. Those are the only places an outsider can guess passwords.
- **Not covered:** the change-password and delete-account forms check the password directly (`check_password`), so axes doesn't see them. Only someone already logged in can reach them, so the risk is low.
- **Settings that must be set** (the defaults are not ideal):
  - a cool-off time, otherwise a locked-out user stays locked until an admin resets them,
  - lockout per username + IP, so nobody can lock a real user out from anywhere,
  - a sensible failure limit.
- **When deploying behind a proxy (nginx, a hosting platform):** axes must be told how to read the real visitor IP. Otherwise every visitor looks like the proxy's IP and one attacker would lock everybody out.
- **No per-IP limit stops a large botnet** (one guess from each of thousands of IPs). The defence there is strong passwords, which the registration rules already enforce.

## 11 Dec 2026 · Brute-force protection with django-axes
*Prompt:* set up django-axes.

### What it does
- After **5 wrong passwords** for the same **username from the same IP address**, that pair is **locked for 15 minutes**. While locked, even the right password is refused, and a "Too many attempts" page is shown with HTTP status **429 Too Many Requests**.
- Each new try during the lockout starts the 15 minutes over (axes default). An attacker who keeps hammering stays locked out.
- A correct login clears the earlier failures (`AXES_RESET_ON_SUCCESS`).
- **Lockout is per username + IP**, not per account:
  - A stranger typing your username wrong can't lock *you* out; you can still log in from your own network.
  - One IP can't keep guessing one account's password.
- **Covered:**
  - the login page and the admin login (both go through Django's `authenticate()`, which axes watches),
  - "Change password" and "Delete account" on Edit profile.

### How it fits into Django (the code)
- `pip install django-axes` (version 9.1.0, officially supports Django 6.1), added to `requirements.txt`.
- **settings.py:**
  - `"axes"` added to `INSTALLED_APPS`. Its migrations create the tables for attempts and lockouts, visible in the admin under "Axes".
  - `axes.middleware.AxesMiddleware` added *last* in `MIDDLEWARE`. When a request is locked out, it replaces the page with the lockout page.
  - `AUTHENTICATION_BACKENDS` = axes' backend first, then Django's normal `ModelBackend`. Every login asks axes first, and axes refuses a locked username + IP *before* any password is checked.
  - The `AXES_*` settings: failure limit 5, cool-off 15 minutes, lockout parameters `[["username", "ip_address"]]` (the inner list means "this combination"), reset on success, and the lockout template.
- **Change password / delete account:**
  - Django's own change-password form checks the password with `user.check_password()`, which axes never sees.
  - New helper `password_is_right()` in `forms.py` checks it with `authenticate()` instead, so a wrong guess counts like a wrong login.
  - `CheckedPasswordChangeForm` (a subclass of Django's `PasswordChangeForm`) and `DeleteAccountForm` use it. They get the `request` so axes knows the IP.
- **Register:** with two login backends, `login()` must be told which one logged the user in, so it now passes `backend="django.contrib.auth.backends.ModelBackend"`.
- **Lockout page:** `templates/registration/locked_out.html`, styled like the login page. `{% widthratio cooloff_timedelta.seconds 60 1 %}` turns the 900-second cool-off into "15 minutes".

### The visitor's real IP (`books/security.py`)
- On this computer, the IP is simply the connection's address (`REMOTE_ADDR`).
- On a real server with a proxy in front (nginx, a hosting platform), `REMOTE_ADDR` is the proxy, the same for every visitor. Then one attacker would lock *everybody* out of that username.
- The proxy writes the real address into the `X-Forwarded-For` header. The visitor can put fake addresses at the start of that header, so only the entries our own proxies appended can be trusted. With N proxies, the real address is the N-th entry from the right.
- N is set by `DJANGO_TRUSTED_PROXY_COUNT` in `.env` (0 here, usually 1 on a server; documented in `.env.example`). With 0, the header is ignored completely, so nobody can dodge the lockout by sending a made-up header.

### How to unlock someone early
- In the admin, under Axes, "Access attempts": delete the row.
- Or run `python manage.py axes_reset` to clear all lockouts, or `axes_reset_username <name>` for one user.

### Tests (34 pass)
- The 5th wrong password returns 429, and then even the right password is refused.
- The lockout is per username + IP: the same user from another IP, and another user from the locked IP, can both still log in.
- A correct login resets the count.
- 5 wrong "current password" entries on Edit profile also lock, and the password stays unchanged.
- Registering still logs you in.
- `client_ip` ignores a fake `X-Forwarded-For` when there is no proxy, and picks the right entry behind one.

## 11 Dec 2026 · English editions first
*Prompt:* make English the first condition when picking books, then popularity.
- **Before:** each book used the edition Goodreads shows by default. For about 2,400 books that was a translation (mostly Arabic or Japanese).
- **Now:** `import_book_graph` looks at *every* edition of each popular work and picks one:
  1. **It must be English.** Either it is marked English (`eng`, `en-US`, `en-GB`...), or it has no language code but a Latin-script title. Many English editions, even main ones, have no code. Function `edition_rank()`; the Latin check is `is_latin()`, which allows accents.
  2. **Then the most-rated English edition wins.** If two editions tie, Goodreads' default edition wins, then the one actually marked English.
  3. **A work with no English edition is left out** (unless it is on somebody's shelf, then it is kept).
- The **cover fallback** also prefers English editions, so an English book never gets a translation's cover.
- **Result:** 85,825 books (64,978 marked English, 20,847 English by title), 2,394 non-English works removed, shelves untouched. A run now takes about 6 minutes, because every edition of a wanted work is parsed, not only the default one.
- Backup from before this run: `data/db-backup-before-english-first.sqlite3`.
- The import test was extended: a more-rated Spanish edition must lose to the English one, and an Arabic-only book must be left out.

## 11 Dec 2026 · Data sources page
*Prompt:* add the Data sources page from the mockup, with the desktop text running edge to edge.
- New page at `/data-sources/` (`templates/books/pages/data_sources.html`), served by Django's ready-made `TemplateView` straight from `urls.py`. It needs no view function because it has no data.
- The "Data sources" link in the footer now goes there and is marked `aria-current` on the page itself.
- **Content from the mockup:**
  - the dataset, with the two citations its licence asks for,
  - the two kinds of ratings,
  - covers, community content, fonts,
  - a corrections e-mail.
- One wording change in the content: "at least 1,000 ratings **and an English edition**, about **86,000**" (after the English-first change).
- **Edge to edge:** the mockup limited the text to 640px (`.doc { width: min(640px, 100%) }`). That rule was left out, so on desktop the text fills the whole 1152px content column, from the logo's edge to the avatar's.
- The `.doc*` styles were added to `style.css`, plus smaller phone sizes. New test: the page loads, shows the citations, and the footer link is marked current. 35 tests pass.

## 11 Dec 2026 · Privacy page
*Prompt:* add the Privacy page from the mockup, with the desktop text running edge to edge like Data sources.
- **New page** at `/privacy/` (`templates/books/pages/privacy.html`), served the same way as Data sources: a `TemplateView` in `urls.py`, no view function.
- **Links to it:**
  - "Privacy" was added to the footer's Project column (marked `aria-current` on the page itself).
  - The "Privacy page" link on Data sources now goes there instead of `#`.
- **New text-page styles** from the mockup CSS: `h3` sub-headings, bullet lists, `code` (cookie names) and the grey "Last updated" line. As on Data sources, there is no 640px limit, so the text fills the content column on desktop.
- **Small changes so the page matches what the site really does:**
  - Shelf names are "Want, Reading, Finished", the labels the site uses (the mockup said "Want to read, Reading, Read").
  - Login lockout: "logging in to **that account** from that address is paused", because axes locks the username + IP pair, not the whole IP.
  - Cookies: added `messages`. Django's notice system ("Profile saved.") stores a short notice in a cookie until the next page shows it.
  - "profile settings" links to Edit profile.
  - "Last updated" is today, 11.12.2026.
- New test: the page loads, the footer link is marked current, and Data sources links to it. 36 tests pass.

## 11 Dec 2026 · Three cards per row on phones (Want, Finished, Liked)
*Prompt:* on phones, make the cards on Want, Finished and Liked smaller so 3 fit in a row instead of 2.
- In the phone block of `style.css`, `.shelf-grid` now has `repeat(3, minmax(0, 1fr))` with an 8px gap (was 2 columns, 12px).
- **The card itself is scaled down to fit:**
  - 6px padding,
  - title 13px, author and date 11px,
  - smaller rating stars (`--size: 12px`).
- **The gold button** ("Start reading" / "Mark as finished") is shorter, with 12px text, and its label may wrap onto two lines on very narrow phones instead of overflowing.
- All rules are scoped to `.shelf-grid`, so the profile and homepage cards, which share `.tbr-card`, are unchanged. Desktop is unchanged.

## 11 Dec 2026 · Feedback page (bug reports and ideas)
*Prompt:* build the feedback form from the mockup (`feedback.html`) and the back-end spec (`feedback_django.md`).

### What the reader sees
- New page at `/feedback/`, linked as "Feedback" in the footer's Project column. Logged-in only: a logged-out visitor is sent to the login page and comes back afterwards.
- A Bug / Idea / Other switch. The question above the box and its placeholder change with the choice ("What happened?", "What's your idea?", "What's on your mind?").
- "Which page?" shows for bugs only. **It starts filled in:** the footer link carries the page it was clicked on (`/feedback/?from=/book/12/`), so a bug report already knows where the reader was.
- The message box uses the same "0 / 2,000" counter as the review boxes (gold near the limit, red at it), instead of the mockup's "2000 characters left", so the whole site counts the same way.
- After sending, the form is replaced by "Thanks — that's been sent" with a "Send another" link.

### How it is stored
- **New model `Report`** (migration `0011_report`): user, kind (bug / idea / other), message (up to 2,000 characters), page_url, user_agent (browser type), created, handled.
- `user` and `user_agent` are filled in by the view, never by the form, because anything the browser sends could be faked.
- `on_delete=CASCADE`: deleting an account deletes its reports too, which keeps the privacy page's promise.
- **The admin is the inbox:** newest first, filters for kind / handled / date, search by text or username, and a "handled" tick box right in the list. What the reader sent is read-only.

### Safety details
- **Line breaks count as one character.** Browsers count a line break as 1 for `maxlength` but send it as 2 (`\r\n`), so the form normalises line breaks before checking the length (the same fix as the reviews). Otherwise a message the browser allowed could be refused.
- **Daily limit:** at most 10 reports per account per 24 hours, so one account can't flood the inbox.
- **POST / redirect / GET:** after saving, the page redirects to `?sent=1`, so reloading can't send the same report twice.
- **`?from=` only accepts this site's own paths**; an address like `//evil.example/` is ignored.
- A page address typed while "Bug" was picked is dropped if the report is then sent as an Idea or Other (even an invalid one won't block sending).

### Privacy page
- New "Feedback" heading under "What we store": message, reported page, browser type and time.
- "Why we use your data": to fix bugs and improve the site.
- "How long we keep it" and "Delete your account" now mention feedback reports.

### Tests
- 8 new tests: login required; a report saves with the user and browser; Idea drops the page; line breaks count as one; empty and too-long messages are refused; the daily limit; the footer link prefill (and that another site's address is ignored); reports are deleted with the account. **44 tests pass.**

## 11 Dec 2026 · Feedback page as a centred card
*Prompt:* make the feedback page a card and centre it.
- The whole page (title, intro text and form) now sits in one dark card (coal, 20px corners), 540px wide, centred both ways in the slate band, like the log-in form.
- New classes in `style.css`: `.doc-page--card` centres the card and `.doc--card` is the card itself, so Privacy and Data sources keep their full-width text layout.
- Inside the card, the form and the "Thanks — that's been sent" box fill the card's width. The Bug / Idea / Other switch and the "sent" box switch to the slate colour so they don't vanish against the coal card.
- **Phones:** less padding (24 / 20px), 14px corners and a 30px title, so the card fits the 16px page margins.

## 11 Dec 2026 · New profile page with reading stats, and page counts
*Prompt:* build the new profile page from the mockup, with three changes: "Pages read" instead of "Reading now", a chart that flips between books and pages, and a box on every book page for the number of pages in your own copy.

### Pages in your copy (book page)
- **New field `UserBook.pages`** (migration `0012_userbook_pages`). It belongs to the reader's entry, not to the book, because editions differ: a paperback and a hardback of the same book can have very different page counts.
- A small "Pages in your copy" box under the dates. It saves in the background like the other shelf controls (on change, or with Enter, which no longer submits the review).
- Allowed: whole numbers from 1 to 20,000. Clear messages for 0, "abc" or a typo like 3,200,000. Clearing the box removes the number.
- Typing pages on a book that isn't on a shelf puts it on Want, the same as the heart does.
- On phones the box gets its own row in the book page's grid, between the dates and the rating.

### The profile page
- The whole page is now one dark band, as in the mockup. A light rule closes off the header, and "Recently read" is now "Recently finished". The header keeps the container width and the centred phone layout from earlier, and "Recently finished" stays one row.
- **New "Your reading stats" section**, with a This year / All time switch. It's a GET form (`?range=all`), so the choice is in the address; it applies on click, and without JavaScript a "Show" button appears.
- **Five tiles:** Books finished, **Pages read** (replaces "Reading now"), Want to read, Average rating, and Average per book (days from start to finish, counting both days).
- **Chart with a Books / Pages switch.**
  - This year: 12 months. All time: one bar per year (up to the last 12).
  - The switch is two plain radio buttons; CSS (`:has`) shows the matching bars, heading and note, so it needs no JavaScript and no page reload.
  - Big page totals are shortened above the bars ("3.6k"); the exact number is in the tooltip.
  - If some finished books have no page count, a note under the pages chart says how many and where to add it.
  - On screens under 420px wide the months become single letters (J F M…) so the labels don't run into each other.
- **Ratings spread** (5 to 1 stars; half stars round up, so 3.5 counts as 4) and **Top genres** (the five most common among the finished books).

### How the numbers are made
- Everything is computed in Python in the new file `books/stats.py`. The template only prints the numbers and uses the ready-made percentages as bar sizes.
- Bars are scaled to the biggest bar, so the tallest month is always full height.
- "This year" counts books with a finish date in the current year. "All time" counts every finished book, but a book with no finish date can't go in the chart.

### Other fixes along the way
- Django's `{# ... #}` comments only work on one line. A two-line one printed its text on the profile page, so the multi-line comments in profile, feedback and privacy now use `{% comment %}`.
- In the colour themes, the profile header now uses the panel colours. The tiles, chart panels and Edit button use the page colours, and empty bar tracks follow the theme.

### Tests
- 8 new tests:
  - Pages field: shown on the book page; saves and clears; puts a book on Want; refuses bad values.
  - Stats: this year (tiles, monthly books and pages, missing page counts, rating spread, genres); all time (per-year columns); the page shows the switches; an empty profile.
- **52 tests pass.**

## 11 Dec 2026 · Profile dividers in the card colour
*Prompt:* make the dividers the same colour as the cards and the other secondary elements.
- The two lines on the profile page (under the header, and above "Your reading stats") were light grey (`--mist`). They now use `--bg-hero`, the same slate colour as the book cards, stat tiles, chart panels and the Edit button, so they read as quiet separators instead of bright lines.
- This works in the colour themes too: `--bg-hero` is each theme's page colour, the same colour its cards use.

## 11 Dec 2026 · Every page uses the profile's colours (dark page, lighter elements)
*Prompt:* switch the colours on all pages so they match the profile page: the background darker, every other element lighter.

### What changed
- **Before:** most pages had a lighter top band (slate `#202628`) over a darker lower band (coal `#171717`), and cards were the opposite colour of whatever they sat on.
- **Now:** every band on every page is coal (the dark colour). Cards, panels, tiles, switches, the "Currently reading" card, the Want/Finished/Liked cards, the theme pickers, the feedback card, the dark "Edit" / "Log out" buttons and the shelf-icon tooltips are all slate, the lighter colour.
- **Unchanged:** inputs, light buttons and the search results' light cards (they were already lighter than the page), and the nav, phone tab bar and footer.

### How
- The token `--bg-hero` (the top band) now points to `--coal` instead of `--slate`, so every page's top band and the body background turn dark in one place.
- The rules that painted an element `--coal` now use `--slate`. The places that used `--bg-hero` to mean "card colour" (profile tiles, panels and dividers) now say `--slate` directly.
- The profile-only overrides from before became the default, so they were removed.
- **Dividers:** the top band and the one under it are now the same colour, so a 2px rule in the card colour marks where one ends. It's under the book page's top part, above the homepage shelves, above search results and above the diary/calendar list, the same as on the profile.
- **Inside the feedback card** (now the lighter colour), its Bug / Idea / Other switch and "sent" box go dark, so they still stand out.
- **Card hover:** cards lighten a touch on hover (`#283034`) instead of turning near-black.

### Colour themes
- The theme rules were the other way round: they gave "ink" text to the top bands and panel text to the cards. That is now reversed: text straight on a page uses the theme's normal text colours, and every card-coloured element uses the ink colours.
- Checked with Lavender on the homepage and the profile.

### Checks
- Screenshots: home, book page, Want, calendar, search, edit profile, profile; plus Lavender. CSS only; 52 tests still pass.

## 11 Dec 2026 · Dividers in the card colour everywhere; new stats tile order
*Prompt:* make every divider on every page the card colour; on the profile stats, put Average rating in the centre, and replace "Want to read" with an average page count per book.

### Dividers
- Every line that separates parts of a page now uses the card colour (`--slate`), like the cards, tiles and panels:
  - Want / Finished / Liked: the line under the title and the line under the filters (were light grey `--text-muted`).
  - Diary and calendar: the line after each month heading and the line between rows (were `--rule`).
  - Edit profile: the line above "Delete account".
  - The section dividers added before (profile, book page, homepage, search, diary) already were.
- **Not changed:** the lines that belong to the nav, the phone tab bar and the footer (they sit on their own colours), and the outlines of buttons and chips (they are borders, not dividers).

### Stats tiles
- New order: **Books finished · Pages read · Average rating · Average book length · Average per book**, so Average rating is the middle tile.
- **"Want to read" is gone.** In its place is **Average book length** (for example "428 pages"): the average page count of the finished books that have one. Books with no page count are left out, so they don't drag the average down. It shows "–" until at least one book has a page count.
- Tests updated: the average is checked (300 and 200 pages → 250; the book with no count is ignored), and "Want to read" must no longer appear. 52 tests pass.

## 11 Dec 2026 · Black header
*Prompt:* make the header black.
- The top bar (logo, links, search, avatar) is now black (`--bg-nav: var(--black)`), the same as the footer, so the dark page sits between a black top and bottom.
- The gold ring around your avatar on the profile page uses `--bg-nav` for its gap, so it follows automatically.
- **Colour themes keep their own coloured header:** `themes.css` sets `--bg-nav` back to the theme's panel colour, because a black bar would clash with Lavender, Steel or Graphite.
- The phone tab bar at the bottom is unchanged (dark grey); it's a separate element.

## 11 Dec 2026 · Header in the card grey (trying it instead of black)
*Prompt:* try the header in the lighter grey used on all the elements.
- The header is now slate (`#202628`, `--bg-nav: var(--slate)`): the same colour as the cards, tiles, panels, switches and dividers. It reads as one more "element" on the dark page instead of a separate black bar.
- Switching between the two looks is one line in `style.css` (`--bg-nav`): `var(--black)` for the black header, `var(--slate)` for this one.
- Themes are unchanged (they keep their own header colour). The phone tab bar is still the darker grey.

## 11 Dec 2026 · Header back to the page colour, with a divider underneath
*Prompt:* go back to the original header colour and give it a bottom stroke like all the other dividers.
- The header is the page colour again (`--bg-nav: var(--coal)`, as it was before the black and grey tries).
- Because the header and the page are now the same colour, a **2px line in the card colour** (`--slate`) runs along its bottom edge, the same colour and thickness as the section dividers on the profile, book page and homepage. It spans the full width, since the header does.
- The header is `box-sizing: border-box`, so the line sits inside its 64px (56px on phones) height and nothing below moves.
- Themes keep their own header colour; the line follows each theme's card colour.

## 11 Dec 2026 · Header divider: only as wide as the page, gone on scroll
*Prompt:* limit the header's bottom line to the width of the other elements, and make it disappear when you scroll down.
- The line under the header is no longer a full-width border. It is now a `.nav::after` strip, 2px tall in the card colour (`--slate`), centred, with width `min(100% - 2 × gutter, content width)`. That is exactly the logo-to-avatar width and matches the section dividers below.
- It is absolutely positioned, so it adds no height and doesn't affect the header's grid.
- Scrolling: `site.js` already adds `.is-scrolled` to the header once the page moves more than 4px. `.nav.is-scrolled::after { opacity: 0 }` fades the line out, and the header's shadow takes over as the edge. Scroll back to the top and the line fades back in.
- Checked at 1440px and 500px wide. Checked in the browser that opacity goes from 1 to 0 after scrolling. Themes get their own card colour automatically.

## 11 Dec 2026 · Profile "Recently finished": 3 books wide on phones
*Prompt:* on the phone, make the profile's finished row 3 books wide like the lists.
- Before, the row dropped to 2 books below 480px. Now it stays at **3 on every phone width**. The rule that switched it to 2 columns was removed, and the row still shows only the first three, with "See all" for the rest.
- The cards use the same compact style as the Want/Finished lists on phones: 6px padding, a smaller title (14px) and smaller author and rating text (11px). The gap between cards is 8px, the same as the lists. The CSS rules are shared through `:is(.shelf-grid, .profile-grid)`, so both always look alike.
- Checked at 500px and in a 380px frame. All three covers fit, and the titles cut off cleanly with "…".

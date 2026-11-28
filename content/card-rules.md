# Card design rules

Rules for every post image (X 1600x900, Instagram/Facebook 1080x1350). Apply them to every new post in posts.yaml, every live post built by scripts/live.py, and any new layout. Set by Joe on 2026-11-28.

## Readability on a phone

All text must be readable on a phone, where an X card shows at roughly a third of its size. Minimum sizes at full resolution: 34px for small labels and the eyebrow, 42px for body text, 36px for the site URL. Headlines and stat figures should be as large as the space allows.

## No wasted space

The content block should fill the card. When a card has little text, make the type larger or add useful content (for live posts, the condition tiles) instead of leaving empty areas. On the wide X format, use the right side rather than leaving it blank.

## City names

On live posts the city is the headline, in large white type, and it always stays on one line. It never wraps. render.py shrinks it until it fits the card width. Instagram uses a smaller maximum size than X because the card is narrower.

## Fit is enforced in code

render.py runs FIT_SCRIPT after layout. It shrinks one-line headlines, stat figures and tile values to their available width, then shrinks the headline and stat until the text block fits the card height. Check a preview of every new layout at both sizes before it posts.

## Live post layout

Eyebrow ("Best time to run today · 5 miles"), the start time as the big stat, the city as the headline, then up to four condition tiles: Temp, Sky, Wind, Rain chance. On X the tiles sit in a column on the right. On Instagram they sit in a 2x2 grid under the city.

## Other standing rules

Rotate the teal, cream, lime and orange themes. No em dashes in any card or post text. Every post includes the site link.

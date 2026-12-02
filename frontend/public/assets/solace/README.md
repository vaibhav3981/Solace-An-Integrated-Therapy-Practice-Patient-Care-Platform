# Solace UI asset starter pack

These assets are original starter artwork for the Solace frontend redesign.

## Folders
- `brand/solace-mark.svg`: brand mark; render the word “Solace” as live HTML text.
- `moods/`: five patient mood characters.
- `groups/`: Anxiety, Depression, and OCD group-card covers.
- `mascots/`: optional compact illustrations for dashboard widgets.
- `decor/night-speckles.svg`: low-contrast background overlay.
- `theme/solace-tokens.css`: starter dark-theme tokens.
- `reference/solace-night-dashboard-reference.png`: visual target, not a pixel-perfect specification.

## Recommended destination in the React project
Copy the folders under `frontend/public/assets/solace/`, preserving their structure.

## Accessibility
Every `<img>` must have useful alt text when it conveys meaning. Decorative mascot and speckle assets should use `alt=""` and `aria-hidden="true"`.

## Notes
- Keep labels and text as live HTML, not baked into images.
- Do not use the group images as clinical labels by themselves; always show the group name in text.
- These are visual assets only. They must not change application logic, API calls, RBAC, or algorithm outputs.

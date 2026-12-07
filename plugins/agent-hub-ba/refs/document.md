# What the two documents hold

Read by `ba-user` at workflow steps 3 and 4. The reader is the user, the PM and customers, never an AI: plain business Vietnamese, no file path, line number, code identifier, or the words agent, subagent, brainstorm, prompt, model.

## Fixed captions and tags (copy byte for byte)

| Key | Text |
|---|---|
| `caption_redrawn` | vẽ lại từ mã nguồn, không phải ảnh chụp |
| `caption_sample` | dữ liệu minh hoạ |
| `caption_proposed` | bố cục đề xuất |
| `tag_estimate` | tạm tính, dev chưa xác nhận |
| `tag_story_points` | đề xuất, team ước lượng lại |
| `caption_unchecked` | chưa qua kiểm tra |
| `note_no_diagrams` | bỏ qua bản vẽ: chưa cài plugin agent-hub-diagrams |

Each screen in the data carries its own `caption` (`caption_redrawn` for an existing screen, `caption_proposed` for a new one) and `kind` (`redrawn` or `proposed`).

## File 1: tai-lieu-nghiep-vu.html

One self-contained file: inline CSS, JS and SVG, no external URL, system fonts, opens offline. Tabs:

| Tab | Holds |
|---|---|
| Bản đồ màn hình | one map per feature branch: columns of screens and arrows; a click opens the mockup |
| Luồng nghiệp vụ | each journey: who, trigger, numbered steps (each screen step links to its mockup), other cases, rules, its drawings |
| Màn hình & trạng thái | every screen: group, who uses it, entry, state, caption |
| Quan sát & điểm cần xác minh | what is unverified, with the screens it touches and the next step |
| Tài liệu nghiệp vụ | the four sections below, open items, changelog |

The four sections of the last tab:

1. **Yêu cầu** in the user's words: who needs what and why; a scope table with `P1`, `P2` or `Ngoài phạm vi` per row.
2. **Luồng sẽ triển khai** in the user's words: numbered steps per journey, with its drawings.
3. **Thời gian từng đầu mục**: every figure tagged `tag_estimate`; the basis line says how it was counted (from the tasks file, from a spec's figure, or from your count of screens and APIs with the per-unit figure used).
4. **Tiêu chí nghiệm thu**: each one reads "Khi ... thì ...", covering the whole feature.

Then **Việc đang mở** (item, who answers) and a changelog line with the source line.

## File 2: ba-ky-thuat.pdf

Printed from `ba-ky-thuat.html` (A4 portrait), after the Scrum templates in the team's scrum folder. Per story:

- User Story: Là / Tôi muốn / Để, and the INVEST check.
- Given-When-Then scenarios.
- Definition of Ready v1 checklist (including at most 8 story points, else split).
- Definition of Done v1 items that apply.
- Test cases in nine columns: Story ID, TC ID, Title, Preconditions, Steps, Expected Result, Priority (Critical, High, Medium, Low), Status, Notes.
- Lark task fields: Ưu tiên (Must, Should, Could), Story Points (1, 2, 3, 5, 8, 13, tagged `tag_story_points`), Squad, Sprint.

Then the sprint and release placement, and the sequence, state and ERD drawings (ERD only when the code has a data model for the feature).

## Data JSON

`.cm-tmp/{task_id}/data.json`; the shape is `templates/ba/sample-data.json`.

| Key | Content |
|---|---|
| `groups` | `{G1: {name, color}}` |
| `screens[]` | `id, name, g, role, type (screen or overlay), kind, caption, entry, state, items[], mock` (mock = the HTML and CSS of the mockup, no script, no external URL) |
| `journeys[]` | `id, g, title, actor, trigger, outcome, steps[], branches[], rules[], drawings[]`; a step is text, a screen id (number), `{out: text}` for outside the app, or `{gap: text}` for an unknown |
| `observations[]` | `id, kind, screens[], text, next` |
| `maps[]` | `id, title, description, cols[], nodes[{id or key, col, row, out}], edges[[from, to, label]]` |
| `drawings[]` | `id, title, checked, file` (path under the work folder, e.g. `diagrams/1-flow.html`); the script inlines its `<svg>` |
| `business` | `title, subtitle, requirement{who, need, why, scope[{item, priority, note}]}, flow[{title, steps[], drawings[]}], timeline{basis, items[{name, days, note}], total}, acceptance[{when, then}], open_items[{item, who}], changelog, source_line` |
| `tech` | `title, subtitle, stories[{id, title, as, want, so, invest{items[{item, ok, note}]}, scenarios[{title, given, when, then}], dor[], dod[], testcases[], lark{priority, sp, squad, sprint}, drawings[]}], placement{sprint, release, notes[]}, drawings[]` |

The source code path field of a screen or journey is never written.

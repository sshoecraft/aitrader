---
name: memory-write-body-must-be-literal-not-shell
description: memory_write does NOT shell-expand: a body of $(cat FILE) is stored verbatim and SUCCEEDS silently. Two agents hit this; one shipped a 9-line stub ar…
metadata:
  type: feedback
---

# `memory_write` body must be literal content — never a shell substitution

## What happened

`.ccmemory/compiled-constitution-prompt-doctrine.md` shipped as a **9-line stub**. Its frontmatter was
correct and complete; its entire body was the literal string:

```
$(cat /tmp/claude-1000/-src-aitrader/<session>/scratchpad/compiled-constitution-prompt-doctrine.md)
```

The agent had drafted a real 290-line article into scratch, then called `memory_write` with
`body="$(cat …)"`, expecting expansion. **MCP tool arguments are not shell.** There is no shell
between the model and the tool, so the string was stored exactly as written.

## Why it is dangerous

It **succeeds**. No error, no warning. The file appears in `memory_list` with a correct, confident
one-line description, so the store looks healthy and the article looks written. It was committed and
survived a session boundary before anyone noticed.

A compiled article is worse than any other file to lose this way: `memory_list` **omits** the raw
notes a `compiled-` article claims to fold. A corrupt article that had cited its sources would have
hidden all of them from every future listing while containing nothing — the notes stay searchable,
but nothing would prompt anyone to search. This one happened to cite nothing, so `folded` stayed
accurate and no memory was hidden. That was luck, not design.

## The rule

Read the file, pass its **actual text** as `body`. If the draft is large and you do not want it in
context, do not try to route around that with a shell trick — either write the memory file directly
(frontmatter + body, which is all `memory_write` produces) or hand the whole job to a subagent that
reads the draft into ITS context and calls `memory_write` there.

Repair used here, since the scratch draft had survived:

```sh
head -7 "$DST" > "$DST.new"; echo "" >> "$DST.new"; cat "$SRC" >> "$DST.new"; mv "$DST.new" "$DST"
```

## Frequency

Not a one-off. Two separate agents made the identical mistake within one hour — the second caught
its own on the first attempt and fixed it before finishing, then found the first still broken on
disk. Assume any agent drafting to scratch will reach for `$(cat …)`.

## Check after writing any compiled article

```sh
grep -l '\$(cat' .ccmemory/*.md        # must return nothing
wc -l .ccmemory/compiled-*.md          # a real article is 100+ lines, never 9
```

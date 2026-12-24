# Recurring defect patterns worth grepping for

> **Read this when:** writing section 9 (Quirks) of any document, when a drill turns up a suspicious
> `SELECT` / join / lock / wait, and before starting a repository-wide defect sweep.
> Reference file of the `abap-documentation` skill.

Patterns that recur across estates, are invisible to a casual read, and each need their own search because no
single grep finds them all.

### Session termination and foreign-lock breaking

Grep every estate for `TH_DELETE_USER`, `TH_DELETE_MODES`, and `ENQUEUE_DELETE` / `DEQUEUE_ALL` applied to locks
the current process did not set. Code that resolves a lock conflict by removing the *other* user is rare, severe,
and never documented by its author. Read the selection condition especially carefully: a filter such as
`WHERE tcode = 'X' OR tcode = 'Y' OR tcode IS INITIAL` looks narrow, but the `IS INITIAL` arm matches every
session whose current-transaction field is blank, which is far broader than the two named transactions. Note also
that the session-id parameter of the termination call defaults to *all sessions of that user*, not the one
holding the lock.

### Foreign-key domain mismatch in a lookup

`SELECT ... FROM <text-table> WHERE <key> = <field>` where `<field>` belongs to a *different* semantic domain
than `<key>`. The syntax is valid, the types are compatible, and the statement silently returns nothing — the
symptom is a permanently blank description rather than an error. Check that the field being compared is really
the key of the table being read, and that no intermediate mapping table was skipped. Pair it with the
missing-`sy-subrc` pattern: with no check, the target field is then overwritten with the initial value.

### Empty exception handling / template residue

`IF sy-subrc <> 0.` followed only by a comment, and in particular the generated comment that the SE37 pattern
insert leaves behind, is a reliable grep for "the author knew a failure was possible and shipped nothing". It is
worth a §9 entry whenever the swallowed exception is an authorization or communication failure.

### Duplicate near-identical routine pairs

Two form routines or methods whose bodies are identical apart from the name. Establish which is wired; the
unwired twin is dead code, and any defect in the live one is usually present in both, so a fix applied to one
silently leaves the other wrong. The same shape at file scale — a forked program with its own copy of every
include — is the higher-value version of this hunt: diff the forks routine by routine and look for a fix present
on one side only.

### Hard-coded waits in background or update processing

`WAIT UP TO n SECONDS` inside a function module called `IN BACKGROUND TASK`, an update module, or a BAdI
implementation. It is almost always a timing workaround for a race the author could not otherwise resolve, it
occupies a work process for the duration, and it makes the surrounding logic order-dependent in a way no caller
can see.

### Wrong-alias join condition (multi-alias self-joins)

When one table is joined several times under different aliases, the `ON` clause of a later join sometimes
constrains an **earlier** alias instead of the one being introduced:

```abap
LEFT OUTER JOIN <tab>          ON <tab>~key = <parent>~key AND <tab>~f = 'A'
LEFT OUTER JOIN <tab> AS alias ON <tab>~key = <other>~key  AND alias~f = 'B'   " <-- alias~key never constrained
```

The new alias is then restricted only by its non-key filter — or by nothing at all — so it matches **every**
row of the table rather than one. With an outer join that multiplies result rows; the caller sees duplicated
lines, or a single arbitrary value where one specific row was intended.

**Why it survives review:** the `ON` clause looks perfectly normal. Both operands are real, different columns,
so the self-comparing-`WHERE` check does not fire, and every alias *is* mentioned somewhere on the line.

**How to find it:** for each `JOIN <tab> AS <alias>`, check that `<alias>~` appears on the **key side** of its
own `ON` clause — not merely somewhere in it. Anything else is suspect.

**Read the neighbours before judging severity.** These cluster: one `SELECT` may carry several address or text
self-joins where some are right and some are wrong. A correct sibling a few lines away is strong evidence of a
slip rather than intent, and it tells you what the author meant — which is exactly what a remediation note
needs. Aliases resolving to contact data (telephone, e-mail) on a document handed to a customer are the
highest-consequence instances.

### Related predicate-level patterns

- **Unescaped host variable named like a column.** `WHERE pernr = pernr` in classic (no `@`) Open SQL is
  ambiguous to a reader. SAP's keyword documentation shows exactly this form (`WHERE carrid = carrid`) as the
  *obsolete spelling* of `WHERE carrid = @carrid`, i.e. the data object is meant
  ([Obsolete Host Variables, 7.50](https://help.sap.com/doc/abapdocu_750_index_htm/7.50/en-US/abenopen_sql_hostvar_obsolete.htm)),
  and does not document a "column wins / always true" resolution. Do **not** report it as an always-true
  predicate; report it as obsolete, ambiguous syntax and recommend `@`. Only call a predicate self-comparing
  when it is written `tab~col = tab~col` or the operand cannot be a data object.
- **Always-true `OR`.** `IF x <> 'A' OR x <> 'B'` — a variable cannot equal both literals, so at least one
  operand is always true. Almost always a mis-typed `AND`.
- **Empty range tables.** `WHERE f IN <range>` with an empty range matches every row. This is how an unfiltered
  API call or a blank selection screen turns into a full-table read — check for an upper bound, not just for a
  filter.
- **Sign tests standing in for indicator fields.** Deriving a classification from the sign of an amount rather
  than from the field that carries it: the two agree until a zero, a reversal or a sign convention differs.

### Before claiming that a predicate never matches

The patterns above are found in the code. This one is made by the reader: a finding that a `WHERE`
condition "never matches", "always matches" or that a branch is dead, written from a misread line. It is
worse than a missed defect, because it sends a developer to repair code that works. The compliance script
cannot see it. Three checks, every time, before such a sentence goes into §9:

1. **Copy, do not retype.** Take the operator and the literals from the source line and quote the line with
   its number. `<>` read as `=`, `GE` read as `GT`, or one wrong character in a literal turns a correct
   filter into a "bug".
2. **Resolve the alias of every field.** In a join, one field name in two tables is two fields:
   `a~status = 'X' AND b~status = 'Y'` is not a contradiction. Name the table with the field in the finding.
3. **Follow every branch that fills a variable in the condition.** A variable that is initial on the path
   you read may be filled by another branch, by a selection-screen default or by the caller.

A claim that has not passed all three is an inference: §11 with its basis, not §9.

### Updates that "clear" fields the client did not send

For an OData service, do not report that an update blanks the properties an app leaves out until the HTTP
method is known: with MERGE / PATCH the framework reads the entity first and unsent properties keep their
value; only a PUT replaces the whole entity. The checks are in `reading-grammars.md`, grammar 2.

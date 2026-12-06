# Contributing to RuralSim

RuralSim is built by RuralSim, LLC (in formation), a wholly owned subsidiary of Get Rural America
Done, LLC (in formation). The code is licensed under the Apache License, Version 2.0 (`LICENSE`); data terms are in
`DATA_LICENSE.md`. By contributing, you agree that your contribution is licensed under those same
terms.

## Sign-off: Developer Certificate of Origin

Every commit must carry a `Signed-off-by` line with your real name, certifying the Developer
Certificate of Origin 1.1 below (also at <https://developercertificate.org/>). Add it with:

```bash
git commit -s
```

A pull request whose commits are not all signed off cannot be merged.

```
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```

## Your copyright stays yours

The sign-off does not transfer your copyright. Copyright notices you add to your own work are kept
as you wrote them.

## Why a sign-off and not a CLA

RuralSim is Apache-2.0, a permissive license, so a sign-off is enough: it certifies that you had
the right to submit your work, and Apache-2.0 already lets everyone use it. A sign-off does not let
RuralSim, LLC relicense your work. If RuralSim ever moved to a copyleft license with a separately
sold commercial license, it would adopt a contributor license agreement before accepting any
outside contribution under that model. No such change is planned (D-409).

## Before you open a pull request

- Read `docs/DECISIONS.md`. Every rule that shapes the code is recorded there, and a change that
  alters one adds a new entry rather than rewriting an old one.
- Results are screening-grade (`docs/LIMITS.md`). Do not describe a result as a finding.
- Political and election variables stay out of every objective and optimizer.
- Do not commit personal contact details, credentials or keys.

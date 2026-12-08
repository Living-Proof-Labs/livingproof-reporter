# Living Proof Reporter

Displays stored results in a browser.

## Scope

Display saved results and synchronized evidence in a browser. The viewer reads JSON
at view time, so older runs benefit from viewer updates. No trial execution or
storage management.

## Current limits

- The static viewer and `serve` are released. Each GitHub release attaches the viewer
  tarball beside the wheel and sdist; the tarball is not published to PyPI.
- Parts of the [repository overview](../README.md) record agreed design that other
  repositories own and track.

## First useful action

Assemble a results folder and the viewer into one static directory, then serve a
results folder locally:

```sh
livingproof report assemble --results-dir DIR --output OUT
livingproof report serve --results-dir DIR
```

Every command and option is on the [Commands](../commands.md) page. What the
reporter reads and writes is on [Contracts](../contracts.md).

- [Documentation home](https://docs.livingprooflabs.com/)
- [Repository overview](../README.md)
- [Contribute](contribute.md)
- [Help](../help.md)

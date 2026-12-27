# Editing German words

## Accept a guess without changing the puzzle

For a local addition, set `WORD_LIST_PATH` to a UTF-8 text file, one word per line, no header:

```text
Blume
Größe
```

The loader trims whitespace, normalizes to Unicode NFC and lowercases each line. Only five letters from `a–z`, `ä`, `ö`, `ü` and `ß` qualify. Do not replace `ß` with `ss` or expand umlauts. Restart all workers to reload. For a shared change, edit [guesses.csv](../woertle/data/guesses.csv) directly in lowercase NFC, one word per line, keeping it sorted and free of duplicates. Despite the extension, this is a single column without a header.

## Add a daily answer

[answers.json](../woertle/data/answers.json) is a nonempty array of dictionary entries. Every answer is also an accepted guess. Add a unique lowercase five-letter noun in alphabetical order, for example:

```json
{
  "word": "wolke",
  "article": "die",
  "plural": "Wolken",
  "definition": "Ansammlung feiner Wassertröpfchen oder Eiskristalle in der Luft.",
  "example": "Eine Wolke verdeckt die Sonne."
}
```

Use `der`, `die` or `das`, and write the plural without an article. Check spelling, gender, inflection and that the sentence illustrates the defined sense. Write original German prose, not copied dictionary text. Run the [contribution checks](../CONTRIBUTING.md) and inspect a finished test board.

Restart all workers together. The saved entry for today does not change; new words become eligible at a later draw without resetting the deck. Removing an answer does not remove it from an independent guess list.

## Sources and rights

The bundled guess list is based on [enz/german-wordlist at 1071d87](https://github.com/enz/german-wordlist/tree/1071d87d9535b57b80ec076c699f2578a28ee9dc) ([CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)), filtered to five letters, normalized and manually edited. That attribution does not establish the provenance or reuse rights of the separate answer catalog, definitions or examples. Verify those rights before redistribution and document the source and license of any imported material.

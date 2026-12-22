# Merging upstream

The original project, [peng-zhihui/ElectronBot](https://github.com/peng-zhihui/ElectronBot) (quiet since February 2025), can still be merged into this repository:

```bash
git remote add upstream https://github.com/peng-zhihui/ElectronBot.git    # once
git fetch upstream
git merge upstream/main
```

Its files now live in `legacy/`. Git's rename detection applies upstream's edits of them there. Files that upstream adds need a look:

- In an existing original folder (for example `1.Hardware/BaseConnector/`), Git reports a "file location" conflict that suggests the path in `legacy/`; `git -c merge.directoryRenames=true merge upstream/main` puts them there directly.
- In a new folder, or directly under a numbered folder, they land among this version's work. Move them into `legacy/` before committing the merge.

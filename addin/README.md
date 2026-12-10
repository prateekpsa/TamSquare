# TamSquare Excel add-in

Built in Phase 4 (`docs/build_plan.md`): Office.js with a shared runtime, custom functions
`TAM.ESTIMATE`, `TAM.RANGE`, `TAM.SOURCE`, and a sources task pane.

Scaffold it then with the Office Yeoman generator (Excel, shared runtime, TypeScript):

```powershell
npx --yes --package yo --package generator-office -- yo office
```

Structure follows `docs/file_structure.md` §4. The add-in calls only the TamSquare API with an
Entra bearer token held in memory; it never holds data-source keys.

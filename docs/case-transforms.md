# Selection Case Transforms

**Selection** menu and the command palette now include VS Code-style case
transforms beyond Uppercase/Lowercase/Title Case:

- **Transform to Snake Case** (`helloWorld again` → `hello_world_again`)
- **Transform to Kebab Case** (`helloWorld again` → `hello-world-again`)
- **Transform to Camel Case** (`hello_world again` → `helloWorldAgain`)
- **Transform to Pascal Case** (`hello_world again` → `HelloWorldAgain`)

Transforms operate on the current selection and understand spaces, underscores,
hyphens, and camel-case boundaries as word separators.

Implementation: `CodeEditorWidget.transform_selection()` and wrapper methods in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_case_transforms.py`.

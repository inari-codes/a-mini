const vscode = require("vscode");
const words = require("./completions.json");

function activate(context) {
  const provider = {
    provideCompletionItems(document) {
      const items = [];
      const seen = new Set();
      function add(word, kind, detail) {
        if (seen.has(word)) return;
        seen.add(word);
        const item = new vscode.CompletionItem(word, kind);
        item.detail = detail;
        items.push(item);
      }
      for (const word of words.keywords)
        add(word, vscode.CompletionItemKind.Keyword, "A Mini keyword");
      for (const word of words.builtins)
        add(word, vscode.CompletionItemKind.Function, "A Mini built-in");
      const source = document.getText();
      const declarations = /^\s*(?:set|let|function|define|alias)\s+([A-Za-z_]\w*)/gm;
      for (const match of source.matchAll(declarations))
        add(match[1], vscode.CompletionItemKind.Variable, "Declared in this file");
      return items;
    }
  };
  context.subscriptions.push(vscode.languages.registerCompletionItemProvider("amini", provider));
}

module.exports = { activate };

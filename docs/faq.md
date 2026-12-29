# FAQ

**Are these 50 AI models running at once?**
No. They are 50 roles with fixed methods. In a normal report about 25 reach a conclusion from the filings with plain code, three refuse by design, and the rest say which data they are missing. A language model is optional and writes 7 to 14 memos.

**Do I need an API key?**
No. SEC data is free and needs only a contact email. Model memos need a provider key or a local model.

**What does it cost to add a model?**
Each analyst reads a fact sheet of roughly 5,000 tokens and writes a few hundred. The core panel makes seven calls. Atlas prints the tokens used. Local models through Ollama cost nothing.

**Where does the share price come from?**
From you, with `--price`. `--quote` looks it up: Tiingo if you set a key, otherwise Yahoo Finance's unofficial endpoint, which may refuse or change.

**Why does it say my favourite stock is overvalued?**
The default cases come from past growth and margins. If you expect something better, enter it: the sliders show what you have to believe for the price to make sense. That is the point of the report.

**Which companies work?**
US-listed companies that file 10-Ks under US-GAAP. Banks, insurers and property companies get a report without a valuation. Foreign companies reporting under IFRS are refused.

**Can it trade?**
No. The desk has no broker code. A separate, disarmed paper-account tool exists under `atlas lab paper` for operators; it cannot reach a live account.

**Does following it make money?**
That has not been shown, and nobody should assume it. It is a way to read filings faster and argue with a price.

**What leaves my computer?**
Requests to sec.gov with your contact email, the ticker if you ask for a quote, and, if you use a hosted model, the fact sheet: filing figures, derived values and the price you entered. No telemetry.

[Back to the README](../README.md)

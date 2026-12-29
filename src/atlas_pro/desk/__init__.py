"""The research desk: one ticker in, one cited, fact-checked report out.

Modules, in the order data flows through them:

``facts``      SEC company facts -> a ``FactBook`` where every number has an ID and a source
``metrics``    ratios and forensic scores derived from the book
``valuation``  scenario DCF and reverse DCF
``agents``     the 50 roles and what each one concludes from the book
``checker``    compares numbers in any text with the book
``llm``        optional model-written memos, filtered through ``checker``
``report``     terminal, Markdown, JSON and HTML output
"""

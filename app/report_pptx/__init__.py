"""Investment presentation as an editable 16:9 PowerPoint file, from the same model as the PDF report (report_pdf.data.build).

    template.py  theme colours and fonts, slide master, layouts with placeholders
    deck.py      one slide, its numbers and its notes; every printed number is booked with its source (the ledger)
    slides.py    which slides a company gets and what they say (rules, no AI)
    pictures.py  16:9 crops with author and licence;  fit.py  text width without installed fonts
    package.py   byte-identical files;  check.py  what a finished file must satisfy
No network, no AI, nothing written to the database.
"""

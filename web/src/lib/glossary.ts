/* KPI glossary for beginners (fix:beginners), English and German. One entry per metric code used in the API.
 * All texts are written for Open Company Facts. Keep each `short` to one or two plain sentences, and say what a high or low
 * value usually means without giving advice. Add codes here, not in components. */

export type GlossaryLang = 'en' | 'de'
export interface GlossaryText { term: string; short: string; read?: string }
export type GlossaryEntry = Record<GlossaryLang, GlossaryText>

export const GLOSSARY: Record<string, GlossaryEntry> = {
  revenue: {
    en: { term: 'Revenue', short: 'Money earned from selling goods and services in the period, before any costs.' },
    de: { term: 'Umsatz', short: 'Erlöse aus dem Verkauf von Waren und Leistungen im Zeitraum, vor Abzug von Kosten.' },
  },
  operating_income: {
    en: { term: 'Operating income (EBIT)', short: 'Profit from the core business before interest and taxes.' },
    de: { term: 'Operatives Ergebnis (EBIT)', short: 'Gewinn aus dem Kerngeschäft vor Zinsen und Steuern.' },
  },
  ebitda: {
    en: { term: 'EBITDA', short: 'Operating profit before depreciation and amortisation; a rough proxy for cash earnings from operations.' },
    de: { term: 'EBITDA', short: 'Operatives Ergebnis vor Abschreibungen; eine grobe Näherung für den operativen Mittelzufluss.' },
  },
  net_income: {
    en: { term: 'Net income', short: 'What is left of revenue after all costs, interest and taxes.' },
    de: { term: 'Jahresüberschuss', short: 'Was vom Umsatz nach allen Kosten, Zinsen und Steuern übrig bleibt.' },
  },
  free_cash_flow: {
    en: { term: 'Free cash flow', short: 'Cash from operations minus investment in fixed assets: money available for debt repayment, dividends or buybacks.' },
    de: { term: 'Free Cashflow', short: 'Operativer Cashflow abzüglich Investitionen in Anlagen: Geld für Tilgung, Dividenden oder Aktienrückkäufe.' },
  },
  net_debt: {
    en: { term: 'Net debt', short: 'Financial debt minus cash. Negative means the company holds more cash than debt.' },
    de: { term: 'Nettofinanzverschuldung', short: 'Finanzschulden abzüglich liquider Mittel. Negativ heißt: mehr Cash als Schulden.' },
  },
  gross_margin: {
    en: { term: 'Gross margin', short: 'Share of revenue left after the direct cost of the goods sold.', read: 'Higher means more room to pay for overheads and research.' },
    de: { term: 'Bruttomarge', short: 'Anteil des Umsatzes, der nach den direkten Herstellungskosten bleibt.', read: 'Höher heißt mehr Spielraum für Verwaltung und Forschung.' },
  },
  operating_margin: {
    en: { term: 'Operating margin', short: 'Operating income as a share of revenue: how much of each euro of sales becomes operating profit.', read: 'Compare within an industry; retailers and software firms differ a lot.' },
    de: { term: 'EBIT-Marge', short: 'Operatives Ergebnis im Verhältnis zum Umsatz: wie viel von jedem Euro Umsatz als operativer Gewinn bleibt.', read: 'Nur innerhalb einer Branche vergleichen; Handel und Software unterscheiden sich stark.' },
  },
  ebitda_margin: {
    en: { term: 'EBITDA margin', short: 'EBITDA as a share of revenue.' },
    de: { term: 'EBITDA-Marge', short: 'EBITDA im Verhältnis zum Umsatz.' },
  },
  pretax_margin: {
    en: { term: 'Pre-tax margin', short: 'Profit before tax as a share of revenue; includes the financial result.' },
    de: { term: 'Vorsteuermarge', short: 'Ergebnis vor Steuern im Verhältnis zum Umsatz; enthält das Finanzergebnis.' },
  },
  net_margin: {
    en: { term: 'Net margin', short: 'Net income as a share of revenue.' },
    de: { term: 'Nettomarge', short: 'Jahresüberschuss im Verhältnis zum Umsatz.' },
  },
  effective_tax_rate: {
    en: { term: 'Effective tax rate', short: 'Income tax expense divided by profit before tax.', read: 'Far from the statutory rate often points to one-off effects.' },
    de: { term: 'Effektive Steuerquote', short: 'Ertragsteueraufwand geteilt durch das Ergebnis vor Steuern.', read: 'Große Abweichungen vom Nominalsatz deuten oft auf Sondereffekte.' },
  },
  rnd_intensity: {
    en: { term: 'R&D intensity', short: 'Research and development spending as a share of revenue.' },
    de: { term: 'F&E-Quote', short: 'Forschungs- und Entwicklungsaufwand im Verhältnis zum Umsatz.' },
  },
  sga_ratio: {
    en: { term: 'SG&A ratio', short: 'Selling, general and administrative costs as a share of revenue.' },
    de: { term: 'Vertriebs- und Verwaltungskostenquote', short: 'Vertriebs- und Verwaltungskosten im Verhältnis zum Umsatz.' },
  },
  roe: {
    en: { term: 'Return on equity (ROE)', short: 'Net income to shareholders divided by their average equity: the return on the owners’ money.', read: 'High ROE with very little equity can come from high debt.' },
    de: { term: 'Eigenkapitalrendite', short: 'Den Aktionären zustehender Gewinn geteilt durch ihr durchschnittliches Eigenkapital.', read: 'Hohe Werte bei sehr wenig Eigenkapital können von hoher Verschuldung kommen.' },
  },
  roa: {
    en: { term: 'Return on assets (ROA)', short: 'Net income divided by average total assets: profit per euro the company has tied up.' },
    de: { term: 'Gesamtkapitalrendite', short: 'Jahresüberschuss geteilt durch die durchschnittliche Bilanzsumme: Gewinn je gebundenem Euro.' },
  },
  roce: {
    en: { term: 'Return on capital employed', short: 'Operating income divided by capital employed (total assets minus current liabilities).' },
    de: { term: 'Rendite auf das eingesetzte Kapital', short: 'Operatives Ergebnis geteilt durch das eingesetzte Kapital (Bilanzsumme minus kurzfristige Verbindlichkeiten).' },
  },
  asset_turnover: {
    en: { term: 'Asset turnover', short: 'Revenue divided by average total assets: how much sales each euro of assets produces.' },
    de: { term: 'Kapitalumschlag', short: 'Umsatz geteilt durch die durchschnittliche Bilanzsumme: wie viel Umsatz jeder Euro Vermögen bringt.' },
  },
  equity_ratio: {
    en: { term: 'Equity ratio', short: 'Equity as a share of total assets: how much of the balance sheet the owners finance.', read: 'Banks and insurers have low ratios by nature.' },
    de: { term: 'Eigenkapitalquote', short: 'Eigenkapital im Verhältnis zur Bilanzsumme: welchen Teil die Eigentümer finanzieren.', read: 'Banken und Versicherer haben von Natur aus niedrige Quoten.' },
  },
  debt_to_equity: {
    en: { term: 'Debt to equity', short: 'Financial debt divided by equity.' },
    de: { term: 'Verschuldungsgrad', short: 'Finanzschulden geteilt durch Eigenkapital.' },
  },
  net_debt_to_ebitda: {
    en: { term: 'Net debt / EBITDA', short: 'Years of EBITDA needed to repay net debt.', read: 'Lenders often watch levels around 3× and above.' },
    de: { term: 'Nettoverschuldung / EBITDA', short: 'Wie viele Jahre EBITDA nötig wären, um die Nettoschulden zu tilgen.', read: 'Kreditgeber achten oft auf Werte ab etwa 3×.' },
  },
  gearing: {
    en: { term: 'Gearing', short: 'Net debt divided by equity.' },
    de: { term: 'Gearing', short: 'Nettofinanzverschuldung geteilt durch Eigenkapital.' },
  },
  current_ratio: {
    en: { term: 'Current ratio', short: 'Current assets divided by current liabilities: can short-term bills be paid from short-term assets?' },
    de: { term: 'Liquidität 3. Grades', short: 'Umlaufvermögen geteilt durch kurzfristige Verbindlichkeiten.' },
  },
  quick_ratio: {
    en: { term: 'Quick ratio', short: 'Like the current ratio, but without inventories, which take time to sell.' },
    de: { term: 'Liquidität 2. Grades', short: 'Wie die Liquidität 3. Grades, aber ohne Vorräte, die erst verkauft werden müssen.' },
  },
  cash_ratio: {
    en: { term: 'Cash ratio', short: 'Cash divided by current liabilities.' },
    de: { term: 'Liquidität 1. Grades', short: 'Liquide Mittel geteilt durch kurzfristige Verbindlichkeiten.' },
  },
  interest_coverage: {
    en: { term: 'Interest coverage', short: 'Operating income divided by interest costs: how many times interest is earned.' },
    de: { term: 'Zinsdeckungsgrad', short: 'Operatives Ergebnis geteilt durch den Zinsaufwand: wie oft die Zinsen verdient werden.' },
  },
  cash_conversion: {
    en: { term: 'Cash conversion', short: 'Operating cash flow divided by net income.', read: 'Well below 1 for several years can mean profits are not turning into cash.' },
    de: { term: 'Cash Conversion', short: 'Operativer Cashflow geteilt durch den Jahresüberschuss.', read: 'Über Jahre deutlich unter 1 kann heißen, dass Gewinne nicht zu Geld werden.' },
  },
  fcf_margin: {
    en: { term: 'Free cash flow margin', short: 'Free cash flow as a share of revenue.' },
    de: { term: 'Free-Cashflow-Marge', short: 'Free Cashflow im Verhältnis zum Umsatz.' },
  },
  capex_to_revenue: {
    en: { term: 'Capex / revenue', short: 'Investment in property, plant, equipment and intangibles as a share of revenue.' },
    de: { term: 'Investitionsquote', short: 'Investitionen in Sachanlagen und immaterielle Werte im Verhältnis zum Umsatz.' },
  },
  capex_to_ocf: {
    en: { term: 'Capex / operating cash flow', short: 'Share of operating cash flow spent on investment.' },
    de: { term: 'Capex / operativer Cashflow', short: 'Anteil des operativen Cashflows, der investiert wird.' },
  },
  inventory_turnover: {
    en: { term: 'Inventory turnover', short: 'Cost of sales divided by average inventories: how often stock is sold and replaced in a year.' },
    de: { term: 'Lagerumschlag', short: 'Umsatzkosten geteilt durch den durchschnittlichen Vorratsbestand: wie oft das Lager im Jahr umgeschlagen wird.' },
  },
  receivable_days: {
    en: { term: 'Receivable days', short: 'Average days customers take to pay.' },
    de: { term: 'Forderungsreichweite (DSO)', short: 'Wie viele Tage Kunden im Schnitt bis zur Zahlung brauchen.' },
  },
  payable_days: {
    en: { term: 'Payable days', short: 'Average days the company takes to pay its suppliers.' },
    de: { term: 'Verbindlichkeitenreichweite (DPO)', short: 'Wie viele Tage das Unternehmen im Schnitt bis zur Zahlung an Lieferanten braucht.' },
  },
  payout_ratio: {
    en: { term: 'Payout ratio', short: 'Dividends paid divided by net income to shareholders.' },
    de: { term: 'Ausschüttungsquote', short: 'Gezahlte Dividenden geteilt durch den den Aktionären zustehenden Gewinn.' },
  },
  shareholder_return_to_fcf: {
    en: { term: 'Shareholder returns / FCF', short: 'Dividends plus share buybacks as a share of free cash flow.', read: 'Above 100 % means more is returned than the business generates.' },
    de: { term: 'Ausschüttungen / FCF', short: 'Dividenden plus Aktienrückkäufe im Verhältnis zum Free Cashflow.', read: 'Über 100 % heißt: mehr ausgeschüttet als erwirtschaftet.' },
  },
  revenue_growth: {
    en: { term: 'Revenue growth', short: 'Change in revenue against the prior fiscal year.' },
    de: { term: 'Umsatzwachstum', short: 'Veränderung des Umsatzes gegenüber dem Vorjahr.' },
  },
  operating_income_growth: {
    en: { term: 'Operating profit growth', short: 'Change in operating income against the prior fiscal year.' },
    de: { term: 'EBIT-Wachstum', short: 'Veränderung des operativen Ergebnisses gegenüber dem Vorjahr.' },
  },
  net_income_growth: {
    en: { term: 'Net income growth', short: 'Change in net income against the prior fiscal year.' },
    de: { term: 'Gewinnwachstum', short: 'Veränderung des Jahresüberschusses gegenüber dem Vorjahr.' },
  },
  eps_growth: {
    en: { term: 'EPS growth', short: 'Change in basic earnings per share against the prior fiscal year.' },
    de: { term: 'EPS-Wachstum', short: 'Veränderung des unverwässerten Ergebnisses je Aktie gegenüber dem Vorjahr.' },
  },
  book_value_per_share: {
    en: { term: 'Book value per share', short: 'Equity to shareholders divided by shares outstanding.' },
    de: { term: 'Buchwert je Aktie', short: 'Den Aktionären zustehendes Eigenkapital geteilt durch die Zahl der Aktien.' },
  },
  market_cap: {
    en: { term: 'Market capitalisation', short: 'Share price times shares outstanding: what the stock market values the equity at.' },
    de: { term: 'Marktkapitalisierung', short: 'Aktienkurs mal Aktienzahl: der Börsenwert des Eigenkapitals.' },
  },
  ev: {
    en: { term: 'Enterprise value', short: 'Market capitalisation plus net debt: a price tag for the whole business, not just the shares.' },
    de: { term: 'Unternehmenswert (EV)', short: 'Marktkapitalisierung plus Nettoschulden: der Preis für das ganze Unternehmen, nicht nur die Aktien.' },
  },
  pe: {
    en: { term: 'Price / earnings (P/E)', short: 'Share price divided by earnings per share: how many years of current profit the price pays for.', read: 'Only meaningful when earnings are positive; compare with peers and the company’s own history.' },
    de: { term: 'Kurs-Gewinn-Verhältnis (KGV)', short: 'Aktienkurs geteilt durch den Gewinn je Aktie: wie viele Jahresgewinne der Kurs bezahlt.', read: 'Nur bei positivem Gewinn aussagekräftig; mit Wettbewerbern und der eigenen Historie vergleichen.' },
  },
  pb: {
    en: { term: 'Price / book (P/B)', short: 'Market capitalisation divided by equity on the balance sheet.' },
    de: { term: 'Kurs-Buchwert-Verhältnis (KBV)', short: 'Marktkapitalisierung geteilt durch das bilanzielle Eigenkapital.' },
  },
  ev_ebitda: {
    en: { term: 'EV / EBITDA', short: 'Enterprise value divided by EBITDA; less affected by debt levels than P/E.' },
    de: { term: 'EV / EBITDA', short: 'Unternehmenswert geteilt durch EBITDA; weniger von der Verschuldung abhängig als das KGV.' },
  },
  dividend_yield: {
    en: { term: 'Dividend yield', short: 'Dividend per share of the last fiscal year divided by the share price.' },
    de: { term: 'Dividendenrendite', short: 'Dividende je Aktie des letzten Geschäftsjahres geteilt durch den Aktienkurs.' },
  },
  piotroski: {
    en: { term: 'Piotroski F-score', short: 'Nine yes/no tests on profitability, debt and efficiency; 0 is weakest, 9 strongest.', read: 'Designed for cheap stocks with high book-to-market; a screen, not a verdict.' },
    de: { term: 'Piotroski F-Score', short: 'Neun Ja/Nein-Tests zu Profitabilität, Verschuldung und Effizienz; 0 ist am schwächsten, 9 am stärksten.', read: 'Ursprünglich für günstige Value-Aktien entwickelt; ein Filter, kein Urteil.' },
  },
  altman: {
    en: { term: 'Altman Z′-score', short: 'Weighted mix of five balance-sheet and earnings ratios that estimates distress risk.', read: 'Built for industrial firms; not meaningful for banks and insurers.' },
    de: { term: 'Altman Z′-Score', short: 'Gewichtete Kombination aus fünf Bilanz- und Ertragskennzahlen, die das Insolvenzrisiko schätzt.', read: 'Für Industrieunternehmen gedacht; bei Banken und Versicherern nicht aussagekräftig.' },
  },
  beneish: {
    en: { term: 'Beneish M-score', short: 'Eight ratios that flag accounting patterns seen in companies that overstated earnings.', read: 'A high value is a reason to read the notes, not proof of anything.' },
    de: { term: 'Beneish M-Score', short: 'Acht Kennzahlen, die Bilanzmuster markieren, wie man sie bei geschönten Gewinnen beobachtet hat.', read: 'Ein hoher Wert ist ein Anlass, den Anhang zu lesen, kein Beweis.' },
  },
  quality: {
    en: { term: 'Quality score', short: 'Open Company Facts score from 0 to 100 that combines profitability, stability, balance-sheet strength and cash generation.' },
    de: { term: 'Qualitäts-Score', short: 'opencompanyfacts-Score von 0 bis 100 aus Profitabilität, Stabilität, Bilanzstärke und Cash-Generierung.' },
  },
}

/** Codes used under another name in some views (overview tiles, screener columns). */
const ALIASES: Record<string, string> = { piotroski_f: 'piotroski', altman_z: 'altman', beneish_m: 'beneish', quality_score: 'quality', ev_to_ebitda: 'ev_ebitda', pe_ratio: 'pe', price_to_book: 'pb' }

export function glossary(code: string, lang: GlossaryLang): GlossaryText | null {
  const e = GLOSSARY[code] ?? GLOSSARY[ALIASES[code] ?? '']
  return e ? e[lang] : null
}

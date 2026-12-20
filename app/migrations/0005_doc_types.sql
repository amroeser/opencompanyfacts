-- 0005: document types beyond annual reports (own taxonomy; idempotent)
-- Quarterly and half-year reports reuse the existing type IR ("Interim report").

insert into filing_categories (key, name, sort_order) values
  ('governance', 'Corporate governance', 3),
  ('investor_communication', 'Investor communication', 6)
on conflict (key) do update set name = excluded.name;

insert into filing_types (code, name, description, category_id, is_periodic)
select v.code, v.name, v.description, c.id, v.periodic
from (values
  ('SR',      'Sustainability report',
   'Sustainability statement or report: environmental, social and governance disclosures (CSRD/ESRS statement, stand-alone sustainability or climate report).',
   'esg', true),
  ('REM',     'Remuneration report',
   'Report on the remuneration of the management and supervisory boards (in Germany under § 162 AktG; kept on the issuer website for ten years).',
   'governance', true),
  ('CGS',     'Corporate governance statement',
   'Corporate governance statement or report, including the declaration of compliance with the corporate governance code.',
   'governance', true),
  ('AGM-INV', 'General meeting invitation',
   'Notice convening the general meeting, with agenda and resolution proposals.',
   'meetings', true),
  ('AGM-RES', 'General meeting voting results',
   'Results of the votes on each agenda item of the general meeting.',
   'meetings', true),
  ('ER',      'Earnings release',
   'Press release or quarterly statement announcing results for a reporting period.',
   'financial_reporting', true),
  ('IP',      'Investor presentation',
   'Slides or fact sheet for investors and analysts (results call, capital markets day, investor fact sheet).',
   'investor_communication', false)
) as v(code, name, description, category_key, periodic)
join filing_categories c on c.key = v.category_key
on conflict (code) do update set name = excluded.name, description = excluded.description,
  category_id = excluded.category_id, is_periodic = excluded.is_periodic;

-- the existing interim type gets a clearer description
update filing_types set description = 'Quarterly or half-year financial report (interim financial statements and interim management report).'
where code = 'IR';

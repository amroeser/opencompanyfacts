-- fund holdings matched by issuer LEI get their own method label
alter table fund_holdings drop constraint if exists fund_holdings_match_method_check;
alter table fund_holdings add constraint fund_holdings_match_method_check check (match_method in ('lei', 'isin', 'cusip', 'name'));

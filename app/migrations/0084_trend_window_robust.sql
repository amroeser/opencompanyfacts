-- Robustness of the window trends (app.trends.window): a cluster sign-flip randomization test (companies of one industry
-- group move together, so they are not independent draws), a cluster bootstrap of the decision (stability), and the
-- decision over neighbouring windows. q_value becomes the larger of the binomial and the cluster test's q, so every
-- reader of q_value applies both; q_binom keeps the binomial one.
alter table trend_window add column if not exists q_binom real;
alter table trend_window add column if not exists p_perm real;
alter table trend_window add column if not exists q_perm real;
alter table trend_window add column if not exists clusters int;
alter table trend_window add column if not exists stability real;
alter table trend_window add column if not exists windows_agree smallint;
alter table trend_window add column if not exists windows_tested smallint;

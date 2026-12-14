WITH boundaries AS (
    SELECT *,
        lead(Date_last_renewal) OVER (PARTITION BY ID ORDER BY Date_last_renewal) AS following_start
    FROM {portfolio}
)
SELECT count(*) AS rows,
       count(DISTINCT ID) AS ids,
       count(DISTINCT ID, Date_last_renewal) AS keys,
       count_if(Lapse > 1) AS multiple,
       count_if(Lapse = 0 AND Date_lapse IS NOT NULL) AS zero_with_date,
       count_if(Date_lapse < Date_last_renewal) AS pre_start,
       count_if(Date_lapse = Date_last_renewal) AS same_day,
       count_if(Date_lapse = Date_last_renewal AND Cost_claims_year > 0) AS same_day_cost,
       count_if(Date_lapse > Date_next_renewal) AS future_stop,
       count_if(Date_lapse = Date_next_renewal AND following_start = Date_next_renewal) AS boundary_row,
       count_if(Premium <= 0) AS nonpositive_premium,
       count_if(Cost_claims_year < 0) AS negative_loss
FROM boundaries

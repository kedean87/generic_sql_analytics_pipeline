SELECT sensor_id, observed_at, temperature_c,
       AVG(temperature_c) OVER (
         PARTITION BY sensor_id ORDER BY observed_at
         ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
       ) AS rolling_3_reading_mean,
       temperature_c - LAG(temperature_c) OVER (
         PARTITION BY sensor_id ORDER BY observed_at
       ) AS change_from_previous_reading
FROM sensor_readings

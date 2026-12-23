SELECT sensor_id, COUNT(*) AS readings,
       AVG(temperature_c) AS mean_temperature_c,
       MIN(temperature_c) AS min_temperature_c,
       MAX(temperature_c) AS max_temperature_c,
       AVG(online) AS online_reading_fraction
FROM sensor_readings
GROUP BY sensor_id

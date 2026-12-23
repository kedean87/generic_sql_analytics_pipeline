# quicker version of the project:

import pandas as pd
df = pd.read_csv('workspace/GithubScripts/generic-sql-analytics-pipeline/data/orders.csv')

# create in-memory sql database
from sqlalchemy import create_engine
engine = create_engine('sqlite://', echo=False)

# verify data was written
with engine.connect() as conn:
    result = conn.execute(text("SELECT * FROM orders")).fetchall()
    print(result)

# read in queries
# set up a config that points to sql commands to set up queries
with open("workspace/GithubScripts/generic-sql-analytics-pipeline/sql/product_rank.sql", "r") as file:
    product_rank_query = file.read()

# read in queries
# set up a config that points to sql commands to set up queries
with open("workspace/GithubScripts/generic-sql-analytics-pipeline/sql/monthly_revenue.sql", "r") as file:
    monthly_revenue_query = file.read()

p_results = None
mr_results = None
with engine.connect() as conn:
    product_rank_result = conn.execute(text(product_rank_query))
    monthly_revenue_result = conn.execute(text(monthly_revenue_query))
    p_results = pd.DataFrame(product_rank_result.fetchall(), columns=product_rank_result.keys())
    mr_results = pd.DataFrame(monthly_revenue_result.fetchall(), columns=monthly_revenue_result.keys())

if p_results is not None:
	print(p_results)

if mr_results is not None:
	print(mr_results)

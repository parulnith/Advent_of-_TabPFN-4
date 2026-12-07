# Detecting Rare Cyberattacks in 10 Million Network Flows with TabPFN-4

This is my entry for **Advent of TabPFN-4 (Day 1, Track 1: Apply it).**

## Use case

For this challenge, I wanted to explore how TabPFN-4's ability to handle 10 million rows can help with network intrusion detection.

Most network connections in the CSE-CIC-IDS2018 dataset are normal. Attacks such as SQL injection, cross-site scripting (XSS), and web brute-force attacks are much less frequent. When we sample large datasets to work within a model's row limit, some of these rare but important examples may be lost.

I used all 10 million rows from the prepared training pool with TabPFN-4's default settings. Compared with using 100K rows, the average recall across the five rarest attack types increased from **50.6% to 83.5%**, while overall accuracy remained around 98.4%. For SQL injection, the number of correctly detected attacks increased from **0 out of 18 to 13 out of 18**.

![Summary of results](results/plots/summary_card.png)

## Dataset and data preparation

I used the publicly available [CSE-CIC-IDS2018 dataset](https://registry.opendata.aws/cse-cic-ids2018/), developed by the Communications Security Establishment (CSE) and the Canadian Institute for Cybersecurity (CIC).

The dataset contains 10 daily CSV files (approximately 6.9 GB) and 16,232,942 network flows after cleaning. Each row represents a network flow with features such as destination port, protocol, flow duration, packet counts, packet sizes, inter-arrival times, and TCP flags. Each flow is labeled as benign traffic or one of 14 attack types.

The preprocessing script downloads the files and uses DuckDB to clean them. It removes duplicate header rows, converts infinity and NaN strings to missing values, and drops IP addresses, flow IDs, timestamps, and eight all-zero columns, leaving 70 numeric features.

I created a stratified 80/20 split with a random seed of 42 and capped the shuffled training pool at 10 million rows. The fixed test set contains 51,529 rows, including 40,000 randomly selected held-out flows and up to 1,000 additional held-out flows per class.

The table below shows how often the three rarest attacks appear at different training sizes.

| Attack type | In 100k rows | In 500k rows | In 1M rows | In 10M rows |
|---|---:|---:|---:|---:|
| SQL Injection | 0 | 1 | 4 | 53 |
| Brute Force -XSS | 1 | 10 | 13 | 140 |
| Brute Force -Web | 2 | 18 | 46 | 364 |

Even with a million training rows, there are only four examples of SQL injection. At 10 million rows, the model has access to 53 examples.

## Experimental setup

I compared TabPFN-4, TabPFN-3.5, and XGBoost at 100K, 500K, and 1M training rows. I also evaluated TabPFN-4 at 10M rows, since TabPFN-3.5 supports up to 1M rows.

Both TabPFN models used the Prior Labs API with default settings. XGBoost ran locally on a 2-core CPU with 200 trees, a maximum depth of 8, and `max_delta_step=1`.

All models were evaluated on the same held-out test set. Alongside overall accuracy, I measured the average recall across the five rarest attack classes: SQL Injection, Brute Force -XSS, Brute Force -Web, DDOS attack-LOIC-UDP, and DoS attacks-Slowloris.

## Results

### Detecting rare attacks

![Rare attacks detected at different training sizes](results/plots/02_rare_attacks_by_scale.png)

As the training size increases from 100K to 10M rows, average recall across the five rarest attack types increases from 50.6% to 83.5%. For SQL injection, TabPFN-4 correctly detects 0 out of 18 attacks at 100K rows, 7 out of 18 at 1M rows, and 13 out of 18 at 10M rows.

Interestingly, overall accuracy remains close to 98.4%. This is because the dataset is highly imbalanced. The test set contains only 18 SQL injection attacks out of 51,529 flows. Correctly detecting 13 additional attacks would increase overall accuracy by just 0.025 percentage points if all other predictions remained unchanged.

Average recall across the five rarest classes gives each of those classes equal weight, regardless of how often it occurs. This makes it easier to see the improvement in detecting rare attacks, which is particularly important in this use case.

### Model comparison

![Scaling and speed](results/plots/01_scaling_and_speed.png)

| Model | Train rows | Accuracy | Average rare attack recall | Upload / fit | Predict | Total time | Hardware |
|---|---:|---:|---:|---:|---:|---:|---|
| XGBoost | 100,000 | 98.36% | 36.3% | 38.6s | 1.1s | 39.7s | Local CPU (2 cores, x86_64) |
| TabPFN-3.5 (default) | 100,000 | 98.39% | 41.0% | 1.7s | 52.6s | 54.3s | Prior Labs API (`v3.5_default`) |
| TabPFN-4 (default) | 100,000 | 98.38% | 50.6% | 3.9s | 11.7s | 15.5s | Prior Labs API (`v4_default`) |
| XGBoost | 500,000 | 98.42% | 52.5% | 212.3s | 1.3s | 213.7s | Local CPU (2 cores, x86_64) |
| TabPFN-3.5 (default) | 500,000 | 98.41% | 62.8% | 7.2s | 516.0s | 523.2s | Prior Labs API (`v3.5_default`) |
| TabPFN-4 (default) | 500,000 | 98.42% | 71.9% | 10.0s | 33.1s | 43.1s | Prior Labs API (`v4_default`) |
| XGBoost | 1,000,000 | 98.41% | 61.1% | 471.4s | 1.5s | 7.9 min | Local CPU (2 cores, x86_64) |
| TabPFN-3.5 (default) | 1,000,000 | 98.41% | 78.2% | 10.4s | 1,752.9s | 29.4 min | Prior Labs API (`v3.5_default`) |
| TabPFN-4 (default) | 1,000,000 | 98.41% | 81.7% | 15.2s | 59.2s | 74.4s | Prior Labs API (`v4_default`) |
| **TabPFN-4 (default)** | **10,000,000** | **98.42%** | **83.5%** | **99.9s** | **1,482.2s** | **26.4 min** | Prior Labs API (`v4_default`) |

At 1M rows, TabPFN-4 is approximately 24 times faster than TabPFN-3.5 in this setup, taking 74.4 seconds compared with 29.4 minutes. Its average rare attack recall is also higher (81.7% compared with 78.2% for TabPFN-3.5 and 61.1% for XGBoost).

TabPFN-4 processes 10M rows in 26.4 minutes, which is less time than TabPFN-3.5 takes to process 1M rows.

![Model comparison](results/plots/03_model_comparison_best_scale.png)

For the hosted models, the timings combine client-side upload/fit time with server-reported prediction time. XGBoost fit and prediction times were measured locally on Ubuntu 24.04 with a 2-core CPU and approximately 8 GB RAM.

## Try it yourself

- [walkthrough.ipynb](walkthrough.ipynb) contains data samples, TabPFN code, saved results, and visualizations. No API key is needed to explore the saved results.
- [preprocess.py](preprocess.py) downloads and prepares the data.
- [run.py](run.py) runs the model comparisons.
- [results/summary.csv](results/summary.csv) and [results/benchmark_results.json](results/benchmark_results.json) contain the saved results.

To rerun the experiments:

```bash
pip install -r requirements.txt
export PRIORLABS_API_KEY="your_prior_labs_api_key"
python run.py --fresh
```

## Final thoughts

What I found particularly interesting in this experiment was that increasing the training data had very little impact on overall accuracy, but made a considerable difference in detecting rare attacks. TabPFN-4's ability to work with 10 million rows allows us to retain more examples of these attacks, without having to downsample the data as aggressively. All of this was achieved with default model settings.

## Dataset reference

- **CSE-CIC-IDS2018:** Communications Security Establishment (CSE) and Canadian Institute for Cybersecurity (CIC), University of New Brunswick. Accessed from [AWS Open Data Registry](https://registry.opendata.aws/cse-cic-ids2018/) ([UNB CIC dataset page](https://www.unb.ca/cic/datasets/ids-2018.html)). Iman Sharafaldin, Arash Habibi Lashkari, and Ali A. Ghorbani, *"Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization"*, ICISSP 2018.

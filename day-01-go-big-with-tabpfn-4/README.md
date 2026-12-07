# Detecting Rare Cyberattacks in 10 Million Network Flows with TabPFN-4

This is my entry for **Advent of TabPFN-4 (Day 1, Track 1: Apply it).**

## Use case

For this challenge, I wanted to explore how TabPFN-4's ability to handle 10 million rows can help with network intrusion detection. The aim is to identify network traffic associated with different types of cyberattacks, particularly those that occur very rarely.

I used the publicly available [CSE-CIC-IDS2018 dataset](https://registry.opendata.aws/cse-cic-ids2018/), which contains over 16 million network flows. Each flow is labeled as normal traffic or one of 14 attack types. The dataset is highly imbalanced, with very few examples of attacks such as SQL injection and cross-site scripting (XSS). When we sample the data down to fit within a model's row limit, we may lose some of these examples altogether.

I compared three models:

- XGBoost with a few manually selected parameters and no extensive hyperparameter tuning.
- TabPFN-3.5 with default settings.
- TabPFN-4 with default settings.

I evaluated all three at 100K, 500K and 1M training rows, and extended TabPFN-4 to 10M rows. The idea was to see how increasing the training data affects both detection performance and runtime.

## Key findings

- **Speed:** At 1M rows, TabPFN-4 took 74.4 seconds compared with 29.4 minutes for TabPFN-3.5, making it approximately 24 times faster in this experiment. TabPFN-4 also processed 10M training rows in 26.4 minutes, less time than TabPFN-3.5 took at 1M rows.

- **Rare attack detection:** The average recall across the five rarest attacks increased from 50.6% at 100K rows to 83.5% at 10M rows with TabPFN-4. At 1M rows, recall was 81.7% for TabPFN-4, 78.2% for TabPFN-3.5 and 61.1% for XGBoost.

- **SQL injection:** At 100K rows, there were no SQL injection examples in the training data, and TabPFN-4 detected none of the 18 attacks in the test set. At 10M rows, it had access to 53 training examples and correctly detected 13 of the 18 attacks.

- **Overall accuracy:** Accuracy remained around 98.4% across training sizes. Since rare attacks make up a very small proportion of the test set, improvements in detecting them have little effect on overall accuracy.

![Summary of results](results/plots/summary_card.png)

## Dataset and experimental setup

I cleaned the 10 CSV files using DuckDB, retained 70 numeric features and created a stratified 80/20 split (seed 42). I used a training pool capped at 10M rows and the same fixed test set of 51,529 flows for every experiment. The test set includes 40,000 randomly selected held-out flows and additional examples from each class to retain rare attacks.

TabPFN-3.5 and TabPFN-4 ran through the Prior Labs API. XGBoost ran locally on a 2-core CPU with 200 trees, a maximum depth of 8 and `max_delta_step=1`.

## Results

### Speed and model comparison

![Scaling and speed](results/plots/01_scaling_and_speed.png)

| Model | Train rows | Test accuracy | Test rare recall (avg) | Upload / fit | Predict | Total time | Hardware |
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

![Model comparison](results/plots/03_model_comparison_best_scale.png)

The TabPFN timings combine client-side upload/fit time with server-reported prediction time. XGBoost fit and prediction times were measured locally on Ubuntu 24.04 with a 2-core CPU and approximately 8 GB RAM.

### Detecting rare attacks

The table below shows how many examples of the three rarest attacks are available at each training size.

| Attack type | 100K train | 500K train | 1M train | 10M train | Held-out test set |
|---|---:|---:|---:|---:|---:|
| SQL Injection | 0 | 1 | 4 | 53 | 18 |
| Brute Force -XSS | 1 | 10 | 13 | 140 | 46 |
| Brute Force -Web | 2 | 18 | 46 | 364 | 123 |

![Rare attacks detected at different training sizes](results/plots/02_rare_attacks_by_scale.png)

Even with 1M training rows, there are only four examples of SQL injection. At 10M rows, there are 53. The number of SQL injection attacks correctly detected by TabPFN-4 increases from 0 out of 18 at 100K rows to 7 out of 18 at 1M rows and 13 out of 18 at 10M rows.

I measured average recall across the five rarest attack classes:

- SQL Injection
- Brute Force -XSS
- Brute Force -Web
- DDOS attack-LOIC-UDP
- DoS attacks-Slowloris

This gives each of these classes equal weight regardless of how often it occurs.

The test set contains just 18 SQL injection attacks out of 51,529 flows. Correctly detecting 13 additional attacks would improve overall accuracy by only 0.025 percentage points, assuming all other predictions remain unchanged. This is why accuracy alone can miss improvements in rare attack detection on imbalanced datasets.

## Try it yourself

- [`walkthrough.ipynb`](walkthrough.ipynb) contains data samples, TabPFN code, saved results, and visualizations. No API key is needed to explore the saved results.
- [`preprocess.py`](preprocess.py) downloads and prepares the data.
- [`run.py`](run.py) runs the model comparisons.
- [`results/summary.csv`](results/summary.csv) and [`results/benchmark_results.json`](results/benchmark_results.json) contain the saved results.

To rerun the experiments:

```bash
pip install -r requirements.txt
export PRIORLABS_API_KEY="your_prior_labs_api_key"
python run.py --fresh
```

## Dataset reference

- **CSE-CIC-IDS2018:** Communications Security Establishment (CSE) and Canadian Institute for Cybersecurity (CIC), University of New Brunswick. Accessed from [AWS Open Data Registry](https://registry.opendata.aws/cse-cic-ids2018/) ([UNB CIC dataset page](https://www.unb.ca/cic/datasets/ids-2018.html)). Iman Sharafaldin, Arash Habibi Lashkari, and Ali A. Ghorbani, *"Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization"*, ICISSP 2018.

import mlflow

experiments = mlflow.search_experiments()
for exp in experiments:
    print(exp.experiment_id, exp.name, exp.artifact_location)

experiment_tags = {
    "project_name": "piuda",
}

experiment = mlflow.set_experiment("interview_eval_baseline")
exp_id = experiment.experiment_id
print("Experiment ID:", exp_id)

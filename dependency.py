from modules.evaluation import EvalModule

app_eval_service = EvalModule()

def get_eval_service():
    return app_eval_service

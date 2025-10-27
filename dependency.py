from modules.evaluation import EvalModule
from services.notification_service import NotificationService

app_eval_service = EvalModule()
app_notification_service = NotificationService()

def get_eval_service():
    return app_eval_service

def get_notification_service():
    return app_notification_service
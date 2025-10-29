import httpx

class NotificationService:
    def __init__(self):
        """
        재사용 가능한 HTTP 클라이언트를 생성.
        """
        # 1. HTTP 클라이언트를 내장
        self.http_client = httpx.AsyncClient()

    async def send_spring_callback(self, session_id: int, user_id: int):
        """
        스프링 서버로 비동기 콜백을 전송합니다.
        """
        url = "https://www.piuda.site/api/ai-webhook/analysis-complete"
        payload = {"session_id": session_id, "user_id": user_id ,"state": 200}
        print(payload)
        try:
            # 2. 내장된 클라이언트를 사용
            response = await self.http_client.post(url, json=payload, timeout=5)
            response.raise_for_status() 
            print(f"[{session_id}] Spring 콜백 전송 완료 (Status: {response.status_code})")
            
        except httpx.RequestError as e:
            print(f"[{session_id}] Spring 콜백 전송 실패: {e}")
            
    async def close(self):
        """애플리케이션 종료 시 클라이언트를 닫아줍니다."""
        await self.http_client.aclose()
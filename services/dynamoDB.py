import boto3
from botocore.exceptions import ClientError

from models.schemas import InterviewData, Turn

# 1. DynamoDB 클라이언트 초기화
dynamodb = boto3.resource('dynamodb', region_name='us-east-1')
table = dynamodb.Table('InterviewLogPiuda')

def query_interview_logs(interviewId:str) -> dict[str, InterviewData] | None:
    print(f"'{interviewId}' interviewId에 대한 데이터 조회 시작...")
    results: Dict[str, InterviewData] = {}
    try:
        response = table.query(
            KeyConditionExpression=boto3.dynamodb.conditions.Key('interviewId').eq(interviewId)
        )
        
        # 3. 결과 출력
        items = response['Items']
        
        if items:
            print(f"총 {len(items)}개의 항목을 찾았습니다.")
            for item in items:
                interview_type = item.get('interviewType')
                interactions = item.get('interactions', [])
                turn_list: List[Turn] = []
                email = item.get('userEmail', '')
                for interaction in interactions:
                    # DynamoDB의 Map(M) 타입 구조에서 값을 가져옵니다.
                    # 제공된 데이터 형태가 일반 JSON이라면, 'M' 키는 필요하지 않을 수 있습니다.
                    # 여기서는 JSON 구조의 리스트라고 가정하고 직접 접근합니다.
                    
                    question = interaction.get('question', '')
                    answer = interaction.get('answer', '')
                    
                    if question and answer:
                        turn_list.append(Turn(question=question, answer=answer))
                
                # 2. InterviewData 모델에 담기
                interview_data = InterviewData(turns=turn_list)
                
                # 3. interviewType을 키로 하여 결과 딕셔너리에 저장
                results[interview_type] = interview_data
            return results, email
        else:
            return None
            print("해당 interviewId와 일치하는 항목이 없습니다.")

    except ClientError as e:
        print(f"쿼리 실패: {e.response['Error']['Message']}")
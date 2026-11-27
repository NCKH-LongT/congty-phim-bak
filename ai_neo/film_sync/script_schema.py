"""Structured shot export compatible with Film Studio script-transfer 1.0."""


def obj(properties):
    return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)


def array(items):
    return dict(type='array', items=items)


TEXT = {'type': 'string'}
CONTENT = obj({'action': TEXT, 'dialogue': TEXT, 'imagePrompt': TEXT, 'motionPrompt': TEXT,
               'durationSeconds': {'type':'number'}, 'referenceFileNames': array(TEXT)})
SHOT = obj({'stableId': TEXT, 'order': {'type':'integer'}, 'content': CONTENT})
SCENE = obj({'stableId': TEXT, 'order': {'type':'integer'}, 'title': TEXT, 'content': CONTENT, 'shots': array(SHOT)})
EPISODES = array(obj({'number': {'type':'integer'}, 'title': TEXT, 'scenes': array(SCENE)}))

SHOT_INSTRUCTIONS = '''
Ngoài output để người dùng đọc, thêm episodes theo script-transfer:
[{"number":1,"title":"Tên tập","scenes":[{"stableId":"scene_01","order":0,"title":"Tên cảnh",
"content":{"action":"...","dialogue":"...","imagePrompt":"...","motionPrompt":"...","durationSeconds":0,"referenceFileNames":[]},
"shots":[{"stableId":"shot_01","order":0,"content":{"action":"...","dialogue":"...","imagePrompt":"...","motionPrompt":"...","durationSeconds":5,"referenceFileNames":[]}}]}]}].
Dùng mã cảnh/shot ổn định, thứ tự không trùng. Bao gồm toàn bộ các shot của phạm vi được giao và đúng thời lượng brief.
Viết action, dialogue, imagePrompt và motionPrompt theo ngôn ngữ phim người dùng đã chốt; khi đổi ngôn ngữ, cập nhật cả các trường này.
Chỉ ghi tên file ảnh chính xác đã có trong đầu vào; thiếu ảnh thì referenceFileNames=[].
Không tự bịa projectId, asset ID hoặc version ID Film Studio; hệ thống gắn sau khi đọc catalog đã duyệt.
'''

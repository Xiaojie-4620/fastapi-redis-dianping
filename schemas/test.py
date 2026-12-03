from pydantic import BaseModel

class UserTest(BaseModel):
    username: str
    hobby: str
    gender: str

    model_config = {
        "populate_by_name": True,
        "from_attributes": True
    }
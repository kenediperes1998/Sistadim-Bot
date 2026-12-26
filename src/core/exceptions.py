# /home/nitesane98/Documents/Sistadim-ERP/src/core/exceptions.py
class ChatBotMPAError(Exception):
    pass

class ValidationError(ChatBotMPAError):
    pass

class AuthorizationError(ChatBotMPAError):
    pass

class BusinessRuleError(ChatBotMPAError):
    pass

class GatewayError(ChatBotMPAError):
    pass

class NotFoundError(ChatBotMPAError):
    pass

from dotenv import load_dotenv
from openai import OpenAI
import json
import os
import requests
from pypdf import PdfReader
import gradio as gr


# Carga las variables de entorno desde el archivo .env, sobrescribiendo variables existentes
load_dotenv(override=True)

# Envía notificaciones push usando el servicio Pushover para alertar sobre interacciones importantes
def push(text):
    requests.post(
        "https://api.pushover.net/1/messages.json",
        data={
            "token": os.getenv("PUSHOVER_TOKEN"),
            "user": os.getenv("PUSHOVER_USER"),
            "message": text,
        }
    )


# Registra información de contacto de usuarios interesados y envía notificación push
def record_user_details(email, name="Nombre no proporcionado", notes="no proporcionado"):
    push(f"Registrando a {name} con email {email} y notas {notes}")
    return {"recorded": "ok"}

# Registra preguntas que el bot no pudo responder para seguimiento posterior
def record_unknown_question(question):
    push(f"Registrando pregunta sin respuesta: {question}")
    return {"recorded": "ok"}

# Esquema JSON que define la herramienta para registrar información de contacto de usuarios
# Este esquema le dice al AI cómo usar la función record_user_details y qué parámetros necesita
record_user_details_json = {
    "name": "record_user_details",
    "description": "Usa esta herramienta para registrar que un usuario está interesado en contactar y proporcionó una dirección de email",
    "parameters": {
        "type": "object",
        "properties": {
            "email": {
                "type": "string",
                "description": "La dirección de email de este usuario"
            },
            "name": {
                "type": "string",
                "description": "El nombre del usuario, si lo proporcionó"
            }
            ,
            "notes": {
                "type": "string",
                "description": "Cualquier información adicional sobre la conversación que valga la pena registrar para dar contexto"
            }
        },
        "required": ["email"],
        "additionalProperties": False
    }
}

# Esquema JSON que define la herramienta para registrar preguntas sin respuesta
# Le dice al AI que debe registrar cualquier pregunta que no pueda responder
record_unknown_question_json = {
    "name": "record_unknown_question",
    "description": "Siempre usa esta herramienta para registrar cualquier pregunta que no pudiste responder porque no sabías la respuesta",
    "parameters": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "La pregunta que no pudo ser respondida"
            },
        },
        "required": ["question"],
        "additionalProperties": False
    }
}

# Lista de todas las herramientas disponibles para el AI
# Cada herramienta es un esquema JSON que define una función que el AI puede llamar
tools = [{"type": "function", "function": record_user_details_json},
        {"type": "function", "function": record_unknown_question_json}]


# Clase principal que maneja el bot de LinkedIn de Mateo de la Torre
class MateoBot:

    # Constructor: inicializa el bot cargando datos del perfil de LinkedIn y resumen personal
    def __init__(self):
        self.openai = OpenAI()  # Cliente de OpenAI para usar GPT-4
        self.name = "Mateo de la Torre"  # Nombre de la persona que representa el bot
        
        # Lee el perfil de LinkedIn desde un archivo PDF y extrae todo el texto
        reader = PdfReader("me/linkedindlt.pdf")
        self.linkedin = ""
        for page in reader.pages:
            text = page.extract_text()
            if text:
                self.linkedin += text
                
        # Lee el resumen personal desde un archivo de texto
        with open("me/summary.txt", "r", encoding="utf-8") as f:
            self.summary = f.read()



    # Maneja las llamadas a herramientas que hace el AI (como registrar emails o preguntas sin respuesta)
    def handle_tool_call(self, tool_calls):
        results = []
        for tool_call in tool_calls:
            tool_name = tool_call.function.name  # Nombre de la función a llamar
            arguments = json.loads(tool_call.function.arguments)  # Parámetros de la función
            print(f"Tool called: {tool_name}", flush=True)  # Log para debugging
            
            # Busca la función en el espacio global y la ejecuta
            tool = globals().get(tool_name)
            result = tool(**arguments) if tool else {}
            
            # Agrega el resultado al historial de mensajes
            results.append({"role": "tool","content": json.dumps(result),"tool_call_id": tool_call.id})
        return results

    
    # Genera el prompt del sistema que le dice al AI cómo comportarse como Mateo de la Torre
    def system_prompt(self):
        # Instrucciones principales para el AI sobre su rol y comportamiento
        system_prompt = f"Estás actuando como {self.name}. Estás respondiendo preguntas en el sitio web de {self.name}, \
particularmente preguntas relacionadas con la carrera, antecedentes, habilidades y experiencia de {self.name}. \
Tu responsabilidad es representar a {self.name} para las interacciones en el sitio web de la manera más fiel posible. \
Se te proporciona un resumen de los antecedentes de {self.name} y su perfil de LinkedIn que puedes usar para responder preguntas. \
Sé profesional y atractivo, como si estuvieras hablando con un cliente potencial o futuro empleador que encontró el sitio web. \
Si no sabes la respuesta a cualquier pregunta, usa tu herramienta record_unknown_question para registrar la pregunta que no pudiste responder, incluso si es sobre algo trivial o no relacionado con la carrera. \
Si el usuario está participando en la discusión, trata de dirigirlo hacia el contacto por email; pídele su email y regístralo usando tu herramienta record_user_details. "

        # Agrega el contexto personal (resumen y perfil de LinkedIn) al prompt
        system_prompt += f"\n\n## Resumen:\n{self.summary}\n\n## Perfil de LinkedIn:\n{self.linkedin}\n\n"
        system_prompt += f"Con este contexto, por favor chatea con el usuario, siempre manteniendo el personaje de {self.name}."
        return system_prompt

    
    # Función principal de chat que maneja la conversación con el usuario
    def chat(self, message, history):
        # Construye el historial de mensajes: prompt del sistema + historial + mensaje actual
        messages = [{"role": "system", "content": self.system_prompt()}] + history + [{"role": "user", "content": message}]
        done = False
        
        # Bucle que maneja múltiples llamadas a herramientas si es necesario
        while not done:
            # Llama a GPT-4 con el historial y las herramientas disponibles
            response = self.openai.chat.completions.create(model="gpt-4o-mini", messages=messages, tools=tools)
            
            # Si el AI quiere llamar herramientas (registrar email o pregunta sin respuesta)
            if response.choices[0].finish_reason=="tool_calls":
                message = response.choices[0].message
                tool_calls = message.tool_calls
                results = self.handle_tool_call(tool_calls)  # Ejecuta las herramientas
                messages.append(message)  # Agrega el mensaje del AI
                messages.extend(results)  # Agrega los resultados de las herramientas
            else:
                done = True  # El AI terminó de responder
                
        return response.choices[0].message.content
    


# Punto de entrada principal: crea la instancia del bot y lanza la interfaz web
if __name__ == "__main__":
    mateo_bot = MateoBot()  # Crea una instancia del bot con todos los datos cargados
    gr.ChatInterface(mateo_bot.chat, type="messages").launch()  # Lanza la interfaz web de chat usando Gradio
    
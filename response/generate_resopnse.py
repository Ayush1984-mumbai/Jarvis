#from Jarvis import *
import random
import pyttsx3
#from data.name import ASSISTANT_NAME

# === Text-to-Speech Setup ===
engine = pyttsx3.init()
engine.setProperty("rate", 175)
voices = engine.getProperty("voices")
engine.setProperty("voice", voices[1].id)  # female voice (optional)

def speak(text: str):
    """Speak the text aloud."""
    engine.say(text)
    engine.runAndWait()

# === Chat Memory ===
user_history = []
ai_history = []

# === Predefined responses ===
generic_responses = [
    "Interesting, tell me more.",
    "I see, that's good to know.",
    "Could you explain that a little further?",
    "That sounds great!",
    "I'm here, listening carefully.",
    "Okay, noted.",
    "Can you clarify what you mean?",
    "Good point!"
]

def generate_response(user_input: str) -> str:
    """Generate a AI response with memory."""
    global user_history, ai_history
    user_history.append(user_input)

    # Rule-based responses
    if "hello" in user_input.lower() or "hi" in user_input.lower():
        response = "Hello! How are you today?"
    elif "how are you" in user_input.lower():
        response = "I am functioning at full capacity, thank you for asking."
    elif "your name" in user_input.lower():
        response = "I am Jarvis, your personal assistant."
    elif "bye" in user_input.lower() or "exit" in user_input.lower():
        response = "Goodbye, sir. Take care."
    else:
        # Context-aware response
        if len(user_history) > 1:
            last_user_input = user_history[-2]
            response = f"Earlier you said '{last_user_input}', and now '{user_input}'. Interesting!"
        else:
            response = random.choice(generic_responses)

    ai_history.append(response)
    return response


# === Run the Assistant ===
if __name__ == "__main__":
    print("🤖 Jarvis AI ready! Type 'exit' to quit.\n")
    while True:
        try:
            user_input = input("You: ")
            if user_input.lower() in ["exit", "quit", "bye"]:
                response = "Goodbye 👋"
                print("AI:", response)
                speak(response)
                break

            response = generate_response(user_input)
            print("AI:", response)
            speak(response)

        except KeyboardInterrupt:
            print("\n🔴 Exiting Jarvis...")
            break

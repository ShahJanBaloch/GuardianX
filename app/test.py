# import sys
# print(sys.executable)


# import os
# print(os.getcwd())



import cv2

# Initialize the camera (0 is usually the default built-in webcam)
cap = cv2.VideoCapture(0)

print("Press 'q' to close the camera window.")

while True:
    # Capture frame-by-frame
    ret, frame = cap.read()
    
    # If the frame was not grabbed successfully, break the loop
    if not ret:
        print("Error: Could not read frame.")
        break

    # Display the resulting frame in a window named 'Webcam Feed'
    cv2.imshow('Webcam Feed', frame)

    # Stop the loop if the 'q' key is pressed
    if cv2.waitKey() & 0xFF == ord('q'):
        break

# Release the camera and close all windows
cap.release()
cv2.destroyAllWindows()

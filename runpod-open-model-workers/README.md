# runpod-open-model-workers

RunPod Flash GPU workers for governed open-model chat.

Deploy from this directory:

```bash
flash build --exclude torch,torchvision,torchaudio --python-version 3.11
flash deploy --app runpod-open-model-workers --env production --exclude torch,torchvision,torchaudio --python-version 3.11
```

Each worker returns an OpenAI-compatible chat completion object. The governance
gateway calls each endpoint through RunPod Flash `/runsync`.

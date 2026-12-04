# HANDOFF — resume upload FormData fix

## Done
- httpClient: no global application/json Content-Type; strip Content-Type for FormData
- profileService.uploadResume / jobService.importPdf: FormData field `file`, Content-Type unset
- Tests: profileResume multipart assert + httpClientUpload.test.ts

## Next
cd frontend && npm ci && npm test && npm run build
Manual: upload PDF, confirm multipart/form-data in Network tab

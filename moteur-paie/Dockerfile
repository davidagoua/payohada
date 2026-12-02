# Moteur de calcul de paie : binaire Go statique dans une image distroless.
FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go test ./... \
 && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/moteur-paie ./cmd/moteur-paie

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/moteur-paie /usr/local/bin/
ENV MOTEUR_PAIE_ADDR=:50051
EXPOSE 50051
USER nonroot:nonroot
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD ["moteur-paie", "sante"]
ENTRYPOINT ["moteur-paie"]

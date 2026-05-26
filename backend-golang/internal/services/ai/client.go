package ai

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"time"
)

// Client for the FastAPI AI Microservice
type Client struct {
	BaseURL    string
	HTTPClient *http.Client
}

func NewClient(baseURL string) *Client {
	return &Client{
		BaseURL: baseURL,
		HTTPClient: &http.Client{
			Timeout: 60 * time.Second,
		},
	}
}

type VisionResponse struct {
	Ingredients []struct {
		Name      string `json:"name"`
		Quantity  string `json:"quantity"`
		RiskLevel string `json:"risk_level"`
	} `json:"ingredients"`
	UrgencyMin      int     `json:"urgency_min"`
	InferenceTimeMS float64 `json:"inference_time_ms"`
}

// AnalyzeReceipt sends a receipt image to the AI service
func (c *Client) AnalyzeReceipt(imageBody io.Reader, contentType string, companyID string) (*VisionResponse, error) {
	url := fmt.Sprintf("%s/vision/analyze/", c.BaseURL)
	
	// Create a buffer to hold the multipart form data
	var b bytes.Buffer
	w := multipart.NewWriter(&b)
	
	// Create the file field "file"
	fw, err := w.CreateFormFile("file", "upload.jpg")
	if err != nil {
		return nil, err
	}
	
	if _, err = io.Copy(fw, imageBody); err != nil {
		return nil, err
	}
	w.Close()

	req, err := http.NewRequest("POST", url, &b)
	if err != nil {
		return nil, err
	}
	
	req.Header.Set("Content-Type", w.FormDataContentType())
	req.Header.Set("X-Company-ID", companyID) // Critical Rule: Pass Company ID


	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("AI service error (%d): %s", resp.StatusCode, string(body))
	}

	var result VisionResponse
	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil {
		return nil, err
	}

	return &result, nil
}

type MenuSuggestRequest struct {
	Ingredients []map[string]interface{} `json:"ingredients"`
}

type MenuSuggestResponse struct {
	SuggestedMenu   string  `json:"suggested_menu"`
	Reasoning       string  `json:"reasoning"`
	InferenceTimeMS float64 `json:"inference_time_ms"`
}

// SuggestMenu calls Nemotron 70B via the AI service
func (c *Client) SuggestMenu(ingredients []map[string]interface{}, companyID string) (*MenuSuggestResponse, error) {
	url := fmt.Sprintf("%s/decision/suggest-menu", c.BaseURL)
	
	reqBody, _ := json.Marshal(MenuSuggestRequest{Ingredients: ingredients})
	req, err := http.NewRequest("POST", url, bytes.NewBuffer(reqBody))
	if err != nil {
		return nil, err
	}
	
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Company-ID", companyID)

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	var result MenuSuggestResponse
	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil {
		return nil, err
	}

	return &result, nil
}

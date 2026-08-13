To build a compliance copilot that can retrieve information from a given set of policy-corpus data

It works as an Ai assistant to make sure right information if surfaced from the sepcific set of docs with citations[], accuracy and is reliable enough to not surface any wrong fact or data

Main features for V1 -
1. A chat interface where questions related to those documents can be asked and the answer is backed by evidence and sources of individual docs and respective section of the doc
2. structured output with answer, citations[], confidence and other relevant metadata to validate the answer and look up when need be
3. abstain from answering when there is no evidence backed by any of the sources
4. evaluation of this whole pipeline with Retrieval rate, citation accuracy, and success rate, abstain score to measure its algorithmic accuracy.

Main features for V2 -
1. Review section with a list of answered that got marked approved and rejected and separate approve/reject buttons with every answer to take the feedback and save every answer along with its question and session id in for the Review section 
2. Error handling and optimization by Logging prompts, latency score for each response, and rough token cost per query.